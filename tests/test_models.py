"""Testes unitários para validação e sanitização dos schemas Pydantic (`models.py`)."""

from __future__ import annotations

from models import (
    AudioAssetCue,
    CutSegment,
    EditPlan,
    FramingConfig,
    SubtitleConfig,
    VisualAssetCue,
)


def test_edit_plan_sanitizes_overlapping_and_out_of_bounds_segments() -> None:
    plan = EditPlan(
        summary_pt="Teste de cortes",
        segments=[
            CutSegment(start=5.0, end=12.0, reason="Bloco 2"),
            CutSegment(start=1.0, end=6.0, reason="Bloco 1 sobreposto"),
            CutSegment(start=15.0, end=25.0, reason="Excede duração"),
            CutSegment(start=13.0, end=13.05, reason="Curto demais"),
        ],
    )

    clean = plan.sanitized(video_duration=20.0)
    assert len(clean.segments) == 2
    assert clean.segments[0].start == 1.0
    assert clean.segments[0].end == 12.0
    assert clean.segments[1].start == 15.0
    assert clean.segments[1].end == 20.0
    assert clean.edited_duration == 16.0


def test_edit_plan_filters_invalid_asset_ids_and_out_of_range_cues() -> None:
    plan = EditPlan(
        summary_pt="Teste de insumos",
        segments=[CutSegment(start=0.0, end=10.0)],
        audio_cues=[
            AudioAssetCue(asset_id="sfx_ok", kind="sfx", start=2.0, volume_db=-6.0),
            AudioAssetCue(asset_id="sfx_inexistente", kind="sfx", start=3.0),
            AudioAssetCue(asset_id="sfx_ok", kind="sfx", start=15.0),
        ],
        visual_cues=[
            VisualAssetCue(asset_id="overlay_ok", kind="overlay", start=1.0, end=4.0),
            VisualAssetCue(asset_id="overlay_fake", kind="overlay", start=1.0, end=4.0),
        ],
        subtitles=SubtitleConfig(enabled=True, style="none"),
        framing=FramingConfig(aspect_ratio="9:16"),
    )

    clean = plan.sanitized(video_duration=10.0, valid_asset_ids={"sfx_ok", "overlay_ok"})
    assert len(clean.audio_cues) == 1
    assert clean.audio_cues[0].asset_id == "sfx_ok"
    assert len(clean.visual_cues) == 1
    assert clean.visual_cues[0].asset_id == "overlay_ok"
    assert clean.subtitles.enabled is False


def test_pick_latest_flash_model_prefers_newest_stable() -> None:
    from ai_director import pick_latest_flash_model

    models = [
        "models/gemini-2.5-flash",
        "models/gemini-3.8-flash",
        "models/gemini-4.2-flash-lite",
        "models/gemini-4.1-flash-preview",
        "models/gemini-4.0-flash",
    ]
    assert pick_latest_flash_model(models) == "gemini-4.0-flash"
