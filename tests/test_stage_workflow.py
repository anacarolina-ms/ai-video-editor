"""Testes unitários para o Staged Workflow e migração/versionamento v2 do StateStore."""

from __future__ import annotations

from pathlib import Path

import pytest

from ai_director import filter_editorial_instruction_history
from core.stage_workflow import (
    build_stage_prompt_directive,
    get_stage_spec,
    list_stage_specs,
    merge_stage_plan,
)
from core.state_store import StateStore
from models import (
    AudioAssetCue,
    AudioPolishConfig,
    CameraEffectCue,
    CutSegment,
    EditPlan,
    FramingConfig,
    SubtitleConfig,
    TextOverlayCue,
    Transcript,
    VideoMetadata,
    VisualAssetCue,
)


def _sample_base_plan() -> EditPlan:
    return EditPlan(
        summary_pt="Rough cut aprovado",
        segments=[CutSegment(start=1.0, end=8.0, reason="Intro limpa")],
        subtitles=SubtitleConfig(enabled=False, style="none"),
        framing=FramingConfig(aspect_ratio="9:16"),
        audio_polish=AudioPolishConfig(warm_voice_eq=True, smooth_compressor=True),
    )


def test_stage_rough_cut_without_base_strips_overlays_and_captions() -> None:
    generated = EditPlan(
        summary_pt="Cortes prontos",
        segments=[CutSegment(start=0.5, end=4.5, reason="Fala principal")],
        subtitles=SubtitleConfig(enabled=True, style="reels_yellow"),
        framing=FramingConfig(aspect_ratio="9:16"),
        audio_polish=AudioPolishConfig(warm_voice_eq=True),
        text_overlays=[TextOverlayCue(text="Indesejado", start=0.5, end=2.0)],
    )
    merged = merge_stage_plan(None, generated, "rough_cut")

    assert len(merged.segments) == 1
    assert merged.segments[0].start == 0.5
    assert merged.framing.aspect_ratio == "9:16"
    assert merged.audio_polish.warm_voice_eq is True
    # Etapa 1 não deve vazar legendas nem overlays
    assert merged.subtitles.enabled is False
    assert merged.text_overlays == []


def test_stage_subtitles_preserves_approved_cuts_and_visuals() -> None:
    base = _sample_base_plan().model_copy(
        update={
            "text_overlays": [TextOverlayCue(text="Hook", start=0.2, end=2.0)],
        }
    )
    generated = EditPlan(
        summary_pt="Legendas atualizadas",
        # Gemini tentou alterar cortes, mas merge_stage_plan deve preservar os cortes aprovados
        segments=[CutSegment(start=0.0, end=20.0, reason="Alterado indevidamente")],
        subtitles=SubtitleConfig(enabled=True, style="reels_yellow", accent_color="pink"),
        text_overlays=[],
    )
    merged = merge_stage_plan(base, generated, "subtitles")

    assert merged.segments == base.segments
    assert merged.text_overlays == base.text_overlays
    assert merged.subtitles.enabled is True
    assert merged.subtitles.style == "reels_yellow"
    assert merged.summary_pt == "Legendas atualizadas"


def test_stage_pacing_audio_only_updates_camera_and_audio_cues() -> None:
    base = _sample_base_plan()
    generated = EditPlan(
        summary_pt="Câmera dinâmica",
        segments=[CutSegment(start=0.0, end=99.0)],
        camera_cues=[CameraEffectCue(kind="snap_zoom", start=1.0, end=2.0)],
    )
    merged = merge_stage_plan(base, generated, "pacing_audio")

    assert merged.segments == base.segments
    assert len(merged.camera_cues) == 1
    assert merged.camera_cues[0].kind == "snap_zoom"


def test_stage_specs_validation_and_directives() -> None:
    specs = list_stage_specs()
    assert {s["id"] for s in specs} == {"full", "rough_cut", "subtitles", "pacing_audio", "visual_polish"}
    assert "ETAPA 1" in build_stage_prompt_directive("rough_cut")
    assert build_stage_prompt_directive("full") == ""
    with pytest.raises(ValueError):
        get_stage_spec("etapa_inexistente")


def test_state_store_v2_stage_versions_and_proxy_path(tmp_path: Path) -> None:
    store = StateStore(tmp_path / "state.db")
    store.create_project(
        project_id="proj_v2",
        user_id=42,
        raw_video_path="C:/raw.mp4",
        metadata=VideoMetadata(width=1080, height=1920, duration=15.0, fps=30.0),
        transcript=Transcript(language="pt", duration=15.0, full_text="oi"),
    )

    store.update_proxy_path("proj_v2", "C:/proxy_540p.mp4")
    v1 = store.save_plan_version("proj_v2", "rough cut", _sample_base_plan(), stage="rough_cut")
    v2 = store.save_plan_version("proj_v2", "legendas", _sample_base_plan(), stage="subtitles")

    assert (v1, v2) == (1, 2)
    proj = store.get_project_by_id("proj_v2")
    assert proj is not None
    assert proj.proxy_video_path == "C:/proxy_540p.mp4"

    versions = store.list_plan_versions("proj_v2")
    assert [v["stage"] for v in versions] == ["rough_cut", "subtitles"]

    recent = store.list_recent_projects(limit=5)
    assert len(recent) == 1
    assert recent[0]["project_id"] == "proj_v2"
    assert recent[0]["version_count"] == 2


def test_filter_editorial_instruction_history_drops_ui_saves_and_caps_tail() -> None:
    history = [
        "Faça cortes rápidos estilo Reels",
        "Ajuste no Inspetor do Web Studio",
        "Auto-save antes de executar etapa IA",
        "Edição direta de JSON no Web Studio",
        "Cortes e correções ajustados pela transcrição no Web Studio",
        "[pacing_audio] Adicione snap zoom nos destaques",
        "Ajuste manual no Web Studio",
        "Deixe a legenda mais minimalista",
    ]
    filtered = filter_editorial_instruction_history(history, max_items=8)
    assert filtered == [
        "Faça cortes rápidos estilo Reels",
        "[pacing_audio] Adicione snap zoom nos destaques",
        "Deixe a legenda mais minimalista",
    ]


def test_stage_visual_polish_merges_meme_sfx_while_preserving_existing_bgm() -> None:
    base = _sample_base_plan().model_copy(
        update={
            "audio_cues": [
                AudioAssetCue(asset_id="bgm_1", kind="bgm", start=0.0, volume_db=-22.0),
                AudioAssetCue(asset_id="sfx_switch", kind="sfx", start=1.5, volume_db=-8.0),
            ]
        }
    )
    generated = EditPlan(
        summary_pt="Memes com clique sincronizado",
        segments=[CutSegment(start=0.0, end=20.0)],
        visual_cues=[VisualAssetCue(asset_id="overlay_meme", kind="overlay", start=3.0, end=5.0)],
        audio_cues=[
            AudioAssetCue(asset_id="bgm_outro", kind="bgm", start=0.0, volume_db=-18.0),
            AudioAssetCue(asset_id="sfx_click", kind="sfx", start=3.0, volume_db=-7.0),
        ],
    )
    merged = merge_stage_plan(base, generated, "visual_polish")

    assert len(merged.visual_cues) == 1
    # Preserva BGM original + SFX switch, adiciona SFX click do meme, ignora troca de BGM
    assert [c.asset_id for c in merged.audio_cues] == ["bgm_1", "sfx_switch", "sfx_click"]
