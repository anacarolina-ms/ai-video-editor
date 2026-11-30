"""Módulo de transcrição com Faster-Whisper (CUDA automático na RTX 2060 + fallback CPU).

- Extrai transcrição com word-level timestamps de vídeos brutos.
- Transcreve mensagens de voz (.ogg) enviadas pelo usuário no Telegram.
"""

from __future__ import annotations

import asyncio
import logging
import os
import subprocess
import sys
import uuid
import wave
from pathlib import Path
from typing import Any

import numpy as np

from config import Settings
from models import Transcript, TranscriptSegment, WordTimestamp

logger = logging.getLogger(__name__)


def _register_nvidia_venv_dlls() -> None:
    """Registra pastas bin de nvidia-cublas/cudnn dentro do venv no Windows, se instaladas."""
    if sys.platform != "win32" or not hasattr(os, "add_dll_directory"):
        return
    site_packages = Path(sys.prefix) / "Lib" / "site-packages" / "nvidia"
    if not site_packages.exists():
        return
    for bin_dir in site_packages.glob("*/bin"):
        if bin_dir.is_dir():
            try:
                os.add_dll_directory(str(bin_dir))
                os.environ["PATH"] = f"{bin_dir};{os.environ.get('PATH', '')}"
            except OSError:
                pass


def _is_cuda_runtime_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(tok in msg for tok in ("cublas", "cudnn", "cuda", "curand", "cufft"))


class Transcriber:
    """Wrapper assíncrono sobre faster-whisper com carregamento preguiçoso e fallback CPU."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._model: Any | None = None
        self._active_device: str = "cpu"
        _register_nvidia_venv_dlls()

    def _load_model(self, *, force_cpu: bool = False) -> Any:
        if self._model is not None and not (force_cpu and self._active_device == "cuda"):
            return self._model

        from faster_whisper import WhisperModel

        requested = "cpu" if force_cpu else self.settings.whisper_device
        model_name = self.settings.whisper_model

        if requested in ("auto", "cuda"):
            try:
                logger.info("Carregando Faster-Whisper '%s' em CUDA (float16)...", model_name)
                self._model = WhisperModel(model_name, device="cuda", compute_type="float16")
                self._active_device = "cuda"
                logger.info("Faster-Whisper pronto em CUDA.")
                return self._model
            except Exception as exc:
                logger.warning("Falha ao inicializar CUDA (%s); usando fallback CPU int8.", exc)

        logger.info("Carregando Faster-Whisper '%s' em CPU (int8)...", model_name)
        self._model = WhisperModel(model_name, device="cpu", compute_type="int8")
        self._active_device = "cpu"
        logger.info("Faster-Whisper pronto em CPU.")
        return self._model

    @staticmethod
    def _extract_audio_wav(media_path: Path, wav_path: Path) -> Path:
        """Extrai áudio mono 16kHz (PCM 16-bit) via FFmpeg para transcrição sem depender do PyAV."""
        cmd = [
            "ffmpeg",
            "-y",
            "-i",
            str(media_path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "pcm_s16le",
            str(wav_path),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if result.returncode != 0:
            tail = "\n".join(result.stderr.splitlines()[-10:])
            raise RuntimeError(f"Erro ao extrair áudio para transcrição:\n{tail}")
        return wav_path

    @staticmethod
    def _load_wav_as_float32(wav_path: Path) -> np.ndarray:
        """Carrega WAV mono 16kHz PCM16 em array numpy float32 [-1.0, 1.0] para o faster-whisper."""
        with wave.open(str(wav_path), "rb") as wf:
            frames = wf.readframes(wf.getnframes())
        audio = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
        return audio

    def _run_video_transcription(self, model: Any, audio_array: np.ndarray) -> Transcript:
        lang = self.settings.whisper_language
        transcribe_kwargs: dict[str, Any] = {
            "language": lang,
            "vad_filter": True,
            "vad_parameters": {
                "min_silence_duration_ms": 300,
                "speech_pad_ms": 200,
            },
            "word_timestamps": True,
        }
        # Preserva disfluências/hesitações ("ééé", "ããã", "hum") na transcrição para o AI Director poder cortá-las
        if lang == "pt":
            transcribe_kwargs["initial_prompt"] = "Transcrição literal mantendo hesitações como ééé, ããã, hum, ah, eh."
        elif lang == "en":
            transcribe_kwargs["initial_prompt"] = "Verbatim transcript keeping filler sounds like uh, um, erm, ah, hmm."

        raw_segments, info = model.transcribe(audio_array, **transcribe_kwargs)

        segments: list[TranscriptSegment] = []
        text_parts: list[str] = []

        for seg in raw_segments:
            words: list[WordTimestamp] = []
            if seg.words:
                for w in seg.words:
                    cleaned_word = (w.word or "").strip()
                    if not cleaned_word:
                        continue
                    w_start = max(0.0, float(w.start))
                    w_end = max(w_start + 0.02, float(w.end))
                    words.append(WordTimestamp(word=cleaned_word, start=round(w_start, 3), end=round(w_end, 3)))

            seg_text = (seg.text or "").strip()
            if seg_text:
                text_parts.append(seg_text)

            segments.append(
                TranscriptSegment(
                    start=round(max(0.0, float(seg.start)), 3),
                    end=round(max(float(seg.start) + 0.05, float(seg.end)), 3),
                    text=seg_text,
                    words=words,
                )
            )

        duration = float(getattr(info, "duration", 0.0) or 0.0)
        if duration <= 0.0 and len(audio_array) > 0:
            duration = len(audio_array) / 16000.0
        if duration <= 0.0 and segments:
            duration = segments[-1].end

        result = Transcript(
            language=str(getattr(info, "language", None) or self.settings.whisper_language or "pt"),
            duration=round(duration, 3),
            full_text=" ".join(text_parts).strip(),
            segments=segments,
        )
        logger.debug(
            "=== TRANSCRIÇÃO COMPLETA (%d segmentos, %.2fs) ===\n%s\n=== FIM DA TRANSCRIÇÃO ===",
            len(result.segments),
            result.duration,
            "\n".join(f"[{s.start:.2f}s -> {s.end:.2f}s] {s.text}" for s in result.segments),
        )
        return result

    def transcribe_video(self, video_path: Path) -> Transcript:
        """Transcreve o vídeo completo com timestamps por palavra e frase."""
        model = self._load_model()
        wav_path = self.settings.temp_raw_dir / f"audio_{uuid.uuid4().hex[:8]}.wav"

        try:
            self._extract_audio_wav(video_path, wav_path)
            audio_array = self._load_wav_as_float32(wav_path)
            try:
                return self._run_video_transcription(model, audio_array)
            except RuntimeError as exc:
                if self._active_device == "cuda" and _is_cuda_runtime_error(exc):
                    logger.warning("CUDA indisponível em runtime (%s); alternando automaticamente para CPU int8...", exc)
                    cpu_model = self._load_model(force_cpu=True)
                    return self._run_video_transcription(cpu_model, audio_array)
                raise
        finally:
            wav_path.unlink(missing_ok=True)

    def transcribe_voice_note(self, audio_path: Path) -> str:
        """Transcreve uma mensagem de voz do usuário enviada no Telegram."""
        model = self._load_model()
        wav_path = self.settings.temp_raw_dir / f"voice_{uuid.uuid4().hex[:8]}.wav"
        try:
            self._extract_audio_wav(audio_path, wav_path)
            audio_array = self._load_wav_as_float32(wav_path)
            try:
                raw_segments, _ = model.transcribe(
                    audio_array,
                    language=self.settings.whisper_language,
                    vad_filter=True,
                    word_timestamps=False,
                )
                return " ".join((seg.text or "").strip() for seg in raw_segments).strip()
            except RuntimeError as exc:
                if self._active_device == "cuda" and _is_cuda_runtime_error(exc):
                    logger.warning("CUDA indisponível em runtime (%s); alternando automaticamente para CPU int8...", exc)
                    cpu_model = self._load_model(force_cpu=True)
                    raw_segments, _ = cpu_model.transcribe(
                        audio_array,
                        language=self.settings.whisper_language,
                        vad_filter=True,
                        word_timestamps=False,
                    )
                    return " ".join((seg.text or "").strip() for seg in raw_segments).strip()
                raise
        finally:
            wav_path.unlink(missing_ok=True)

    async def transcribe_video_async(self, video_path: Path) -> Transcript:
        return await asyncio.to_thread(self.transcribe_video, video_path)

    async def transcribe_voice_note_async(self, audio_path: Path) -> str:
        return await asyncio.to_thread(self.transcribe_voice_note, audio_path)
