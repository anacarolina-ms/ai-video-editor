"""Testes unitários para validação e sanitização dos schemas Pydantic (`models.py`)."""

from __future__ import annotations

from models import (
    AudioAssetCue,
    CameraEffectCue,
    CutSegment,
    EditPlan,
    FramingConfig,
    RetroWindowCue,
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


def test_edit_plan_sanitizes_viral_effects_and_builds_gemini_schema() -> None:
    from ai_director import build_gemini_response_schema

    plan = EditPlan(
        summary_pt="Teste de efeitos virais",
        segments=[
            CutSegment(start=0.0, end=5.0, camera_motion="snap_zoom"),
            CutSegment(start=6.0, end=11.0, camera_motion="slow_push_in"),
        ],
        camera_cues=[
            CameraEffectCue(kind="snap_zoom", start=1.0, end=2.5),
            CameraEffectCue(kind="slow_push_in", start=4.0, end=15.0),
            CameraEffectCue(kind="snap_zoom", start=2.0, end=2.05),  # curto demais
        ],
        retro_windows=[
            RetroWindowCue(
                style="win95",
                title="  erro.exe  ",
                text="  Compilando café...  ",
                start=1.5,
                end=4.5,
                position="top_right",
                icon="error",
            ),
            RetroWindowCue(
                style="macos_classic",
                title="Alert",
                text="Curto demais",
                start=2.0,
                end=2.1,
            ),
        ],
        visual_cues=[
            VisualAssetCue(
                asset_id="meme_1",
                kind="image",
                start=2.0,
                end=5.0,
                position="pip_top_right",
                border_style="white_rounded",
                animate_pop=True,
            )
        ],
    )

    clean = plan.sanitized(video_duration=12.0, valid_asset_ids={"meme_1"})
    assert clean.segments[0].camera_motion == "snap_zoom"
    assert clean.segments[1].camera_motion == "slow_push_in"
    assert len(clean.camera_cues) == 2
    assert clean.camera_cues[0].target_scale == 1.15
    assert clean.camera_cues[1].target_scale == 1.05
    assert clean.camera_cues[1].end == 10.0  # clamped to edited_duration

    assert len(clean.retro_windows) == 1
    assert clean.retro_windows[0].title == "erro.exe"
    assert clean.retro_windows[0].text == "Compilando café..."

    schema = build_gemini_response_schema(EditPlan)
    assert "camera_cues" in schema["properties"]
    assert "retro_windows" in schema["properties"]
    assert "camera_cues" in schema["required"]
    assert "retro_windows" in schema["required"]
