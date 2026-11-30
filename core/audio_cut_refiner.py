"""Refinamento acústico de cortes (Waveform/RMS) e detecção de hesitações/pausas intra-frase.

Evita dois problemas clássicos de cortes baseados apenas nos timestamps do Whisper:
1. "Morder" o final/início de palavras (estende a borda até o vale de silêncio real no áudio).
2. Deixar hesitações ("ééé...", "ããã...", "hum...") e pausas internas invisíveis ao AI Director.
"""

from __future__ import annotations

import logging
import re
import shutil
import subprocess
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from models import CutSegment, EditPlan, Transcript, WordTimestamp

logger = logging.getLogger(__name__)

# Padrões comuns de hesitação/preenchimento vocal em PT/EN (evita falsos positivos como o artigo "um" em PT!)
_HESITATION_RE = re.compile(
    r"^(?:e{2,}h*|e+h+|a{2,}h*|a+h+|u+h+m*|u{2,}m+|u+m{2,}|h+u+m+|h+m+|o{2,}h*|o+h+|m{2,}|e+r+m+)$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class HesitationSpan:
    """Trecho de hesitação vocal detectado na transcrição palavra por palavra."""

    start: float
    end: float
    word: str


def _strip_accents_alnum(token: str) -> str:
    decomposed = unicodedata.normalize("NFKD", token.lower())
    without = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", "", without)


def _find_ffmpeg() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    winget_root = Path.home() / "AppData" / "Local" / "Microsoft" / "WinGet" / "Packages"
    if winget_root.exists():
        matches = list(winget_root.glob("Gyan.FFmpeg*/**/ffmpeg.exe"))
        if matches:
            return str(matches[0])
    return "ffmpeg"


def extract_mono_pcm_float32(media_path: Path, sample_rate: int = 16000) -> np.ndarray | None:
    """Extrai áudio mono float32 [-1.0, 1.0] diretamente via pipe do FFmpeg (sem arquivo temporário)."""
    if not media_path.is_file():
        return None
    ffmpeg_bin = _find_ffmpeg()
    cmd = [
        ffmpeg_bin,
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(media_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        str(sample_rate),
        "-f",
        "s16le",
        "pipe:1",
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, check=False, timeout=30)
        if res.returncode != 0 or not res.stdout:
            return None
        pcm = np.frombuffer(res.stdout, dtype=np.int16).astype(np.float32) / 32768.0
        return pcm
    except Exception as exc:
        logger.debug("Falha ao extrair PCM para refinamento de cortes (%s).", exc)
        return None


def compute_rms_db_envelope(
    audio: np.ndarray,
    *,
    sample_rate: int = 16000,
    frame_ms: int = 10,
) -> np.ndarray:
    """Calcula a envoltória de energia RMS em dBFS por janela de `frame_ms` (padrão: 10ms)."""
    samples_per_frame = max(1, int(sample_rate * frame_ms / 1000))
    n_frames = len(audio) // samples_per_frame
    if n_frames <= 0:
        return np.array([-90.0], dtype=np.float32)

    trimmed = audio[: n_frames * samples_per_frame].reshape(n_frames, samples_per_frame)
    rms = np.sqrt(np.mean(trimmed * trimmed, axis=1) + 1e-12)
    db = 20.0 * np.log10(np.maximum(rms, 1e-5))
    return db.astype(np.float32)


def is_hesitation_word(
    word: WordTimestamp,
    prev_word: WordTimestamp | None,
    next_word: WordTimestamp | None,
) -> bool:
    """Identifica sons de hesitação ("ééé...", "ããã...", "hum...", "uhm...") com base no texto e contexto."""
    norm = _strip_accents_alnum(word.word)
    if not norm:
        return False

    dur = max(0.0, word.end - word.start)
    gap_before = (word.start - prev_word.end) if prev_word is not None else 0.5
    gap_after = (next_word.start - word.end) if next_word is not None else 0.5
    is_isolated = gap_before >= 0.18 or gap_after >= 0.18

    # Hesitações explícitas multi-caractere ("hum", "hmm", "uhm", "erm", "eh", "ah", "eee", "aaa")
    if len(norm) >= 2 and _HESITATION_RE.match(norm):
        return True

    # Vogal única ("é", "ã", "a", "e"): só classifica como hesitação se estiver isolada entre pausas
    # ou for muito prolongada e isolada (nunca corta "e"/"a" normais dentro de uma frase fluida)
    if norm in {"e", "a"} and (
        (gap_before >= 0.22 and gap_after >= 0.22)
        or (dur >= 0.45 and is_isolated)
    ):
        return True

    # "tipo" / "ne" isolado e prolongado entre pausas
    if norm in {"tipo", "ne"} and is_isolated and gap_before >= 0.25 and gap_after >= 0.25:
        return True

    return False


def detect_hesitations(words: list[WordTimestamp]) -> list[HesitationSpan]:
    """Retorna lista de hesitações vocais detectadas na transcrição palavra por palavra."""
    spans: list[HesitationSpan] = []
    for idx, w in enumerate(words):
        prev_w = words[idx - 1] if idx > 0 else None
        next_w = words[idx + 1] if idx + 1 < len(words) else None
        if is_hesitation_word(w, prev_w, next_w):
            spans.append(HesitationSpan(start=w.start, end=w.end, word=w.word.strip()))
    return spans


def _time_to_idx(t: float, frame_ms: int, n_frames: int) -> int:
    return max(0, min(n_frames - 1, int(round(t * 1000.0 / frame_ms))))


def _idx_to_time(idx: int, frame_ms: int) -> float:
    return (idx * frame_ms) / 1000.0


def refine_cut_segments(
    segments: list[CutSegment],
    words: list[WordTimestamp],
    audio_envelope_db: np.ndarray | None,
    video_duration: float,
    *,
    frame_ms: int = 10,
    silence_db: float = -38.0,
    max_extend_end_sec: float = 0.35,
    max_pull_start_sec: float = 0.25,
    tail_pad_sec: float = 0.06,
    lead_pad_sec: float = 0.05,
) -> list[CutSegment]:
    """Refina bordas de `CutSegment` usando proteção de palavra + vale de silêncio RMS.

    - Nunca corta no meio de uma palavra ativa do Whisper.
    - Se o áudio ainda estiver falando em `seg.end`, estende suavemente até cair abaixo de `silence_db`.
    - Se o áudio já estiver falando em `seg.start`, recua suavemente até o silêncio anterior.
    - Garante segmentos ordenados e sem sobreposição.
    """
    if not segments:
        return segments

    ordered = sorted(segments, key=lambda s: (s.start, s.end))
    n_frames = len(audio_envelope_db) if audio_envelope_db is not None and len(audio_envelope_db) > 0 else 0

    # Limiar adaptativo: garante que não fique abaixo do piso de ruído do ambiente
    eff_silence_db = silence_db
    if n_frames > 0 and audio_envelope_db is not None:
        noise_floor = float(np.percentile(audio_envelope_db, 12))
        eff_silence_db = max(silence_db, min(-22.0, noise_floor + 6.0))

    refined: list[CutSegment] = []

    for idx, seg in enumerate(ordered):
        start = max(0.0, min(seg.start, video_duration))
        end = max(0.0, min(seg.end, video_duration))
        prev_end_limit = refined[-1].end if refined else 0.0
        next_start_limit = ordered[idx + 1].start if idx + 1 < len(ordered) else video_duration

        # 1. Proteção de palavra (nunca cortar no meio de uma palavra ativa)
        if words:
            for w in words:
                # Borda inicial dentro de uma palavra
                if start > 0.05 and w.start < start < w.end:
                    # Se estamos mais perto do início da palavra, recua para incluí-la inteira; senão pula para depois
                    if (start - w.start) <= (w.end - start):
                        start = max(prev_end_limit, w.start - lead_pad_sec)
                    else:
                        start = min(end - 0.1, w.end)
                # Borda final dentro de uma palavra -> estende para não morder o final
                if end < video_duration - 0.05 and w.start < end < w.end:
                    end = min(next_start_limit, w.end + tail_pad_sec)

        # 2. Refinamento pela energia real do áudio (waveform RMS)
        if n_frames > 0 and audio_envelope_db is not None:
            # 2a. Borda final (`end`): se ainda houver som acima do silêncio, estende até o vale de silêncio
            if end < video_duration - 0.05:
                cur_i = _time_to_idx(end, frame_ms, n_frames)
                max_end_t = min(video_duration, next_start_limit, end + max_extend_end_sec)
                max_i = _time_to_idx(max_end_t, frame_ms, n_frames)

                if audio_envelope_db[cur_i] > eff_silence_db:
                    # Escaneia adiante buscando 3 frames consecutivos (30ms) de silêncio
                    found_i: int | None = None
                    quiet_run = 0
                    for fi in range(cur_i, max_i + 1):
                        if audio_envelope_db[fi] <= eff_silence_db:
                            quiet_run += 1
                            if quiet_run >= 3:
                                found_i = fi - 2
                                break
                        else:
                            quiet_run = 0
                    if found_i is not None:
                        end = min(max_end_t, _idx_to_time(found_i, frame_ms) + tail_pad_sec)
                    else:
                        # Não achou silêncio total na janela; pega o ponto de menor energia
                        window = audio_envelope_db[cur_i : max_i + 1]
                        if len(window) > 0:
                            min_rel = int(np.argmin(window))
                            end = min(max_end_t, _idx_to_time(cur_i + min_rel, frame_ms))

            # 2b. Borda inicial (`start`): se já começou a falar, recua até o vale de silêncio anterior
            if start > 0.05:
                cur_i = _time_to_idx(start, frame_ms, n_frames)
                min_start_t = max(prev_end_limit, start - max_pull_start_sec)
                min_i = _time_to_idx(min_start_t, frame_ms, n_frames)

                if audio_envelope_db[cur_i] > eff_silence_db:
                    found_i = None
                    quiet_run = 0
                    for fi in range(cur_i, min_i - 1, -1):
                        if audio_envelope_db[fi] <= eff_silence_db:
                            quiet_run += 1
                            if quiet_run >= 3:
                                found_i = fi + 2
                                break
                        else:
                            quiet_run = 0
                    if found_i is not None:
                        start = max(min_start_t, _idx_to_time(found_i, frame_ms) - lead_pad_sec)
                    else:
                        window = audio_envelope_db[min_i : cur_i + 1]
                        if len(window) > 0:
                            min_rel = int(np.argmin(window))
                            start = max(min_start_t, _idx_to_time(min_i + min_rel, frame_ms))

        start = round(max(prev_end_limit, min(start, video_duration)), 3)
        end = round(max(start, min(end, video_duration)), 3)
        if end - start < 0.15:
            continue

        refined.append(seg.model_copy(update={"start": start, "end": end}))

    return refined or ordered


def refine_edit_plan_cuts(
    plan: EditPlan,
    raw_video_path: Path,
    words: list[WordTimestamp],
    video_duration: float,
) -> EditPlan:
    """Aplica o refinamento acústico de cortes ao `EditPlan` quando há cortes/trim na timeline."""
    # Se é um único segmento cobrindo praticamente o vídeo inteiro, não há bordas de corte para refinar
    if (
        len(plan.segments) == 1
        and plan.segments[0].start <= 0.05
        and plan.segments[0].end >= video_duration - 0.1
    ):
        return plan

    audio = extract_mono_pcm_float32(raw_video_path)
    envelope = compute_rms_db_envelope(audio) if audio is not None else None
    refined_segments = refine_cut_segments(
        plan.segments,
        words=words,
        audio_envelope_db=envelope,
        video_duration=video_duration,
    )
    return plan.model_copy(update={"segments": refined_segments})
