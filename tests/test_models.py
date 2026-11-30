"""Testes unitários para validação e sanitização dos schemas Pydantic (`models.py`)."""

from __future__ import annotations

from models import (
    AudioAssetCue,
    CameraEffectCue,
    CutSegment,
    EditPlan,
    FramedCardLayoutConfig,
    FramingConfig,
    RetroWindowCue,
    SubtitleConfig,
    SubtitleStyleOverride,
    TextOverlayCue,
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
    assert "framed_card" in schema["properties"]
    assert "camera_cues" in schema["required"]
    assert "retro_windows" in schema["required"]
    assert "framed_card" in schema["required"]


def test_edit_plan_sanitizes_framed_card_collage_stickers_and_hook_headline() -> None:
    plan = EditPlan(
        summary_pt="Teste card centralizado e colagem lateral",
        segments=[CutSegment(start=0.0, end=8.0)],
        framing=FramingConfig(aspect_ratio="9:16"),
        framed_card=FramedCardLayoutConfig(
            enabled=True,
            background_preset="hot_pink",
            background_hex=" #ff007f ",
            card_width_ratio=0.80,
            card_radius=24,
            top_headline="  você é o diferencial  ",
            bottom_tagline="  sua perspectiva importa  ",
            text_color="white",
            font_name="  Inter  ",
        ),
        text_overlays=[
            TextOverlayCue(
                text="gancho principal",
                kind="hook_headline",
                start=0.5,
                end=3.0,
                position="top",
                accent_color="white",
            )
        ],
        visual_cues=[
            VisualAssetCue(
                asset_id="sticker_1",
                kind="image",
                start=1.0,
                end=3.5,
                position="side_left_upper",
                scale_ratio=0.22,
                border_style="collage_sticker",
                animate_pop=True,
            ),
            VisualAssetCue(
                asset_id="sticker_2",
                kind="image",
                start=4.0,
                end=6.5,
                position="side_right_lower",
                scale_ratio=0.24,
                border_style="collage_sticker",
                animate_pop=True,
            ),
        ],
    )

    clean = plan.sanitized(video_duration=8.0, valid_asset_ids={"sticker_1", "sticker_2"})
    assert clean.framed_card.enabled is True
    assert clean.framed_card.background_hex == "#FF007F"
    assert clean.framed_card.resolved_background_color() == "#FF007F"
    assert clean.framed_card.top_headline == "você é o diferencial"
    assert clean.framed_card.bottom_tagline == "sua perspectiva importa"
    assert clean.framed_card.font_name == "Inter"
    assert clean.text_overlays[0].kind == "hook_headline"
    assert clean.visual_cues[0].position == "side_left_upper"
    assert clean.visual_cues[0].border_style == "collage_sticker"
    assert clean.visual_cues[1].position == "side_right_lower"

    # Invalid hex falls back to preset color
    bad_hex_plan = plan.model_copy(
        update={
            "framed_card": FramedCardLayoutConfig(
                enabled=True,
                background_preset="electric_purple",
                background_hex="not-a-hex",
            )
        }
    )
    clean_bad = bad_hex_plan.sanitized(video_duration=8.0, valid_asset_ids=set())
    assert clean_bad.framed_card.background_hex is None
    assert clean_bad.framed_card.resolved_background_color() == "#7B2CBF"


def test_edit_plan_sanitizes_subtitle_text_case_and_timed_overrides() -> None:
    from ai_director import build_gemini_response_schema

    plan = EditPlan(
        summary_pt="Teste legenda minúscula e troca temporizada",
        segments=[CutSegment(start=0.0, end=75.0)],
        subtitles=SubtitleConfig(
            enabled=True,
            style="reels_white",
            text_case="lowercase",
            accent_color="pink",
        ),
        subtitle_overrides=[
            SubtitleStyleOverride(
                start=30.0,
                end=60.0,
                style="word_by_word_thin",
                text_case="lowercase",
                font_name="  Inter  ",
            ),
            SubtitleStyleOverride(
                start=70.0,
                end=70.05,  # curto demais -> descartado
                style="minimal_bottom",
            ),
        ],
    )

    clean = plan.sanitized(video_duration=75.0)
    assert clean.subtitles.text_case == "lowercase"
    assert len(clean.subtitle_overrides) == 1
    assert clean.subtitle_overrides[0].style == "word_by_word_thin"
    assert clean.subtitle_overrides[0].start == 30.0
    assert clean.subtitle_overrides[0].end == 60.0
    assert clean.subtitle_overrides[0].font_name == "Inter"

    schema = build_gemini_response_schema(EditPlan)
    assert "subtitle_overrides" in schema["properties"]
    assert "subtitle_overrides" in schema["required"]


def test_prune_orphaned_sfx_removes_unpaired_sfx_on_adjustment_and_explicit_request() -> None:
    from ai_director import prune_orphaned_sfx

    previous = EditPlan(
        summary_pt="v1",
        segments=[CutSegment(start=0.0, end=20.0)],
        text_overlays=[
            TextOverlayCue(text="KEEP", kind="impact_word", start=5.0, end=7.0),
            TextOverlayCue(text="REMOVED", kind="impact_word", start=12.0, end=14.0),
        ],
        audio_cues=[
            AudioAssetCue(asset_id="bgm_1", kind="bgm", start=0.0, volume_db=-22.0),
            AudioAssetCue(asset_id="sfx_keep", kind="sfx", start=5.0, volume_db=-7.0),
            AudioAssetCue(asset_id="sfx_removed", kind="sfx", start=12.0, volume_db=-7.0),
        ],
    )

    # Caso 1: Gemini removeu "REMOVED" em 12.0 mas esqueceu de tirar sfx_removed em 12.0
    updated = previous.model_copy(
        update={"text_overlays": [previous.text_overlays[0]]}
    )
    cleaned = prune_orphaned_sfx(updated, previous_plan=previous, user_instruction="tire REMOVED")
    assert [c.asset_id for c in cleaned.audio_cues] == ["bgm_1", "sfx_keep"]

    # Caso 2: Usuário pede explicitamente para remover efeito sonoro tocando sozinho (sem efeito visual)
    with_stray = EditPlan(
        summary_pt="v2",
        segments=[CutSegment(start=0.0, end=20.0)],
        text_overlays=[TextOverlayCue(text="KEEP", kind="impact_word", start=5.0, end=7.0)],
        audio_cues=[
            AudioAssetCue(asset_id="bgm_1", kind="bgm", start=0.0, volume_db=-22.0),
            AudioAssetCue(asset_id="sfx_keep", kind="sfx", start=5.0, volume_db=-7.0),
            AudioAssetCue(asset_id="sfx_stray", kind="sfx", start=16.5, volume_db=-7.0),
        ],
    )
    cleaned_explicit = prune_orphaned_sfx(
        with_stray,
        user_instruction="remova o efeito sonoro ocorrendo sozinho sem efeito visual no video",
    )
    assert [c.asset_id for c in cleaned_explicit.audio_cues] == ["bgm_1", "sfx_keep"]


def test_sanitized_strips_unsafe_css_chars_from_font_names() -> None:
    plan = EditPlan(
        summary_pt="Teste sanitização de fonte",
        segments=[CutSegment(start=0.0, end=5.0)],
        subtitles=SubtitleConfig(font_name="Inter'; color:red;"),
        framed_card=FramedCardLayoutConfig(enabled=True, font_name='Montserrat"\\{}'),
    ).sanitized(video_duration=5.0)
    assert plan.subtitles.font_name == "Inter color:red"
    assert plan.framed_card.font_name == "Montserrat"
