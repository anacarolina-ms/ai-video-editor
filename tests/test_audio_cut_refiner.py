"""Testes unitários para refinamento acústico de cortes e detecção de hesitações/pausas."""

from __future__ import annotations

import numpy as np

from ai_director import _format_transcript_for_prompt
from core.audio_cut_refiner import (
    compute_rms_db_envelope,
    detect_hesitations,
    refine_cut_segments,
)
from models import CutSegment, Transcript, TranscriptSegment, WordTimestamp


def test_refine_cut_segments_protects_word_boundaries_and_snaps_to_silence() -> None:
    # 5 segundos de áudio a 10ms/frame = 500 frames
    # Fala ativa entre 0.50s e 2.20s (-15 dBFS); silêncio de 2.20s a 3.30s (-65 dBFS);
    # Segunda fala entre 3.30s e 4.60s (-15 dBFS)
    env = np.full(500, -65.0, dtype=np.float32)
    env[50:220] = -15.0
    env[330:460] = -15.0

    words = [
        WordTimestamp(word="olá", start=0.50, end=0.90),
        WordTimestamp(word="pessoal", start=1.50, end=2.12),
        WordTimestamp(word="agora", start=3.35, end=3.80),
        WordTimestamp(word="vamos", start=3.90, end=4.50),
    ]

    # Gemini cortou cedo demais no primeiro segmento (2.05s, mordendo "pessoal" e antes do silêncio em 2.20s)
    # e entrou tarde no segundo segmento (3.40s, mordendo o começo de "agora")
    raw_segments = [
        CutSegment(start=0.0, end=2.05),
        CutSegment(start=3.40, end=5.0),
    ]

    refined = refine_cut_segments(
        raw_segments,
        words=words,
        audio_envelope_db=env,
        video_duration=5.0,
    )

    assert len(refined) == 2
    # Borda final estendida até após o fim da fala (2.20s) + respiro (~0.06s)
    assert refined[0].end >= 2.20
    assert refined[0].end <= 2.35
    # Borda inicial recuada até antes do ataque da palavra em 3.30s
    assert refined[1].start <= 3.30
    assert refined[1].start >= 3.15
    assert refined[0].end < refined[1].start


def test_compute_rms_db_envelope_distinguishes_speech_and_silence() -> None:
    sr = 16000
    silence = np.zeros(sr // 2, dtype=np.float32)  # 0.5s
    t = np.linspace(0, 0.5, sr // 2, endpoint=False, dtype=np.float32)
    tone = 0.25 * np.sin(2 * np.pi * 440.0 * t).astype(np.float32)
    audio = np.concatenate([silence, tone])

    env = compute_rms_db_envelope(audio, sample_rate=sr, frame_ms=10)
    assert len(env) == 100
    assert float(np.mean(env[:45])) < -60.0
    assert float(np.mean(env[55:])) > -20.0


def test_detect_hesitations_and_format_transcript_exposes_pauses_and_fillers() -> None:
    words = [
        WordTimestamp(word="Eu", start=0.20, end=0.35),
        WordTimestamp(word="gosto", start=0.36, end=0.70),
        WordTimestamp(word="ééé", start=0.95, end=1.40),
        WordTimestamp(word="de", start=1.85, end=2.00),
        WordTimestamp(word="programar", start=2.01, end=2.60),
    ]
    hesitations = detect_hesitations(words)
    assert len(hesitations) == 1
    assert hesitations[0].word == "ééé"
    assert hesitations[0].start == 0.95
    assert hesitations[0].end == 1.40

    transcript = Transcript(
        language="pt",
        duration=3.5,
        full_text="Eu gosto ééé de programar",
        segments=[
            TranscriptSegment(
                start=0.20,
                end=2.60,
                text="Eu gosto ééé de programar",
                words=words,
            )
        ],
    )
    formatted = _format_transcript_for_prompt(transcript)
    assert "[HESITAÇÃO: 0.95s -> 1.40s" in formatted
    assert "[PAUSA: 1.40s -> 1.85s" in formatted
    assert "[0.20s -> 0.70s] Eu gosto" in formatted
    assert "[1.85s -> 2.60s] de programar" in formatted


def test_detect_hesitations_does_not_flag_portuguese_articles_um_e_a() -> None:
    words = [
        WordTimestamp(word="antes", start=56.00, end=56.35),
        WordTimestamp(word="de", start=56.35, end=56.48),
        WordTimestamp(word="começar", start=56.48, end=57.00),
        WordTimestamp(word="um", start=57.00, end=57.15),
        WordTimestamp(word="curso", start=57.15, end=57.60),
        WordTimestamp(word="e", start=57.60, end=57.95),
        WordTimestamp(word="a", start=57.95, end=58.30),
        WordTimestamp(word="oportunidade", start=58.30, end=59.10),
    ]
    hesitations = detect_hesitations(words)
    assert hesitations == []
