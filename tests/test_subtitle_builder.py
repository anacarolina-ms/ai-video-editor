"""Testes unitários para remapeamento de timestamps pós-corte e geração `.ass`."""

from __future__ import annotations

from pathlib import Path

from models import (
    AudioAssetCue,
    CameraEffectCue,
    CutSegment,
    EditPlan,
    RetroWindowCue,
    SubtitleConfig,
    SubtitleReplacement,
    TextOverlayCue,
    VisualAssetCue,
    WordTimestamp,
)
from subtitle_builder import (
    ACCENT_ASS_COLORS,
    apply_subtitle_replacements,
    build_ass_subtitles,
    remap_words_to_edited_timeline,
    snap_impact_cues_to_words,
)


def test_remap_words_removes_cut_gaps_accurately() -> None:
    words = [
        WordTimestamp(word="Olá", start=0.5, end=1.0),
        WordTimestamp(word="pausa_cortada", start=3.0, end=4.0),
        WordTimestamp(word="mundo", start=6.5, end=7.2),
    ]
    # Mantém [0.0..2.0] (2s) e [6.0..8.0] (2s); remove [2.0..6.0]
    segments = [
        CutSegment(start=0.0, end=2.0),
        CutSegment(start=6.0, end=8.0),
    ]

    remapped = remap_words_to_edited_timeline(words, segments)
    assert [w.word for w in remapped] == ["Olá", "mundo"]
    assert remapped[0].start == 0.5
    assert remapped[0].end == 1.0
    # "mundo" estava em 6.5..7.2 no original -> 2.0 + (6.5 - 6.0) = 2.5..3.2
    assert remapped[1].start == 2.5
    assert remapped[1].end == 3.2


def test_remap_words_deduplicates_word_straddling_touching_segments() -> None:
    words = [
        WordTimestamp(word="falar", start=10.20, end=10.62),
        WordTimestamp(word="um", start=10.62, end=10.82),
        WordTimestamp(word="pouco", start=10.82, end=11.20),
    ]
    # Dois segmentos contíguos divididos bem no meio de "um" (10.71)
    segments = [
        CutSegment(start=10.00, end=10.71),
        CutSegment(start=10.71, end=11.30),
    ]
    remapped = remap_words_to_edited_timeline(words, segments)
    assert [w.word for w in remapped] == ["falar", "um", "pouco"]
    assert remapped[1].start == 0.62
    assert remapped[1].end == 0.82


def test_build_ass_subtitles_generates_valid_reels_yellow_file(tmp_path: Path) -> None:
    words = [
        WordTimestamp(word="Fala", start=0.2, end=0.6),
        WordTimestamp(word="galera", start=0.6, end=1.1),
    ]
    segments = [CutSegment(start=0.0, end=2.0)]
    out_file = tmp_path / "subs.ass"

    result = build_ass_subtitles(
        words=words,
        segments=segments,
        config=SubtitleConfig(enabled=True, style="reels_yellow", accent_color="yellow", highlight_active_word=True),
        play_res_x=720,
        play_res_y=1280,
        output_path=out_file,
    )

    assert result == out_file
    content = out_file.read_text(encoding="utf-8")
    assert "[Script Info]" in content
    assert "PlayResX: 720" in content
    assert "PlayResY: 1280" in content
    assert ACCENT_ASS_COLORS["yellow"] in content
    assert "Dialogue:" in content


def test_build_ass_supports_brand_accents_and_text_overlays(tmp_path: Path) -> None:
    out_file = tmp_path / "overlays.ass"
    overlays = [
        TextOverlayCue(text="chapter 0: work + life", kind="chapter_handwritten", start=0.0, end=2.0, accent_color="pink"),
        TextOverlayCue(text="será mesmo?", kind="irony_callout", start=2.5, end=4.0, accent_color="blue"),
        TextOverlayCue(text="> timeskip to lunch...", kind="timeskip_text", start=5.0, end=7.0, accent_color="orange"),
    ]
    result = build_ass_subtitles(
        words=[],
        segments=[CutSegment(start=0.0, end=10.0)],
        config=SubtitleConfig(enabled=False, style="none"),
        play_res_x=1920,
        play_res_y=1080,
        output_path=out_file,
        text_overlays=overlays,
    )
    assert result == out_file
    content = out_file.read_text(encoding="utf-8")
    assert "ChapterHandwritten" in content
    assert "IronyCallout" in content
    assert "TimeskipMono" in content
    assert ACCENT_ASS_COLORS["pink"] in content
    assert ACCENT_ASS_COLORS["blue"] in content
    assert ACCENT_ASS_COLORS["orange"] in content


def test_apply_subtitle_replacements_fixes_single_and_multiword_typos() -> None:
    words = [
        WordTimestamp(word="Eu", start=0.0, end=0.3),
        WordTimestamp(word="programo", start=0.3, end=0.5),
        WordTimestamp(word="em", start=0.5, end=0.7),
        WordTimestamp(word="Paiton,", start=0.7, end=1.1),
        WordTimestamp(word="faço", start=1.1, end=1.3),
        WordTimestamp(word="megatrônica", start=1.3, end=2.0),
        WordTimestamp(word="no", start=2.0, end=2.2),
        WordTimestamp(word="ensalado", start=2.2, end=2.7),
        WordTimestamp(word="de", start=2.7, end=2.9),
        WordTimestamp(word="aula.", start=2.9, end=3.2),
    ]
    reps = [
        SubtitleReplacement(wrong="Paiton", correct="Python"),
        SubtitleReplacement(wrong="megatrônica", correct="mecatrônica"),
        SubtitleReplacement(wrong="no ensalado de aula", correct="em sala de aula"),
    ]
    fixed = apply_subtitle_replacements(words, reps)
    assert [w.word for w in fixed] == [
        "Eu",
        "programo",
        "em",
        "Python,",
        "faço",
        "mecatrônica",
        "em",
        "sala",
        "de",
        "aula.",
    ]
    assert fixed[3].start == 0.7 and fixed[3].end == 1.1


def test_snap_impact_cues_to_exact_spoken_word_and_shifts_sfx() -> None:
    words = [
        WordTimestamp(word="Eu", start=10.0, end=10.2),
        WordTimestamp(word="estudo", start=10.2, end=10.8),
        WordTimestamp(word="Mecatrônica", start=13.45, end=14.1),
    ]
    plan = EditPlan(
        summary_pt="Teste de snap",
        segments=[CutSegment(start=0.0, end=20.0)],
        text_overlays=[
            TextOverlayCue(
                text="Mecatrônica",
                kind="impact_word",
                start=10.5,
                end=12.5,
                accent_color="purple",
                outline=False,
            )
        ],
        audio_cues=[AudioAssetCue(asset_id="sfx_1", kind="sfx", start=10.5, volume_db=-8.0)],
    )
    snapped = snap_impact_cues_to_words(plan, words)
    assert snapped.text_overlays[0].start == 13.45
    assert snapped.audio_cues[0].start == 13.45


def test_snap_syncs_impact_pip_camera_and_retro_across_jump_cuts() -> None:
    # Original timeline has a 5.0s silence gap between 2.0s and 7.0s
    words = [
        WordTimestamp(word="Oi", start=0.2, end=0.5),
        WordTimestamp(word="pessoal,", start=0.5, end=1.1),
        WordTimestamp(word="deu", start=7.4, end=7.6),
        WordTimestamp(word="um", start=7.6, end=7.75),
        WordTimestamp(word="erro", start=7.75, end=8.2),
        WordTimestamp(word="bizarro", start=8.2, end=8.8),
        WordTimestamp(word="no", start=8.9, end=9.1),
        WordTimestamp(word="código", start=9.1, end=9.7),
    ]
    plan = EditPlan(
        summary_pt="Teste sync com jump cuts",
        segments=[
            CutSegment(start=0.0, end=2.0),   # edited: 0.0 -> 2.0
            CutSegment(start=7.0, end=10.5),  # edited: 2.0 -> 5.5 (shift -5.0s)
        ],
        text_overlays=[
            TextOverlayCue(
                text="BIZARRO",
                kind="impact_word",
                start=4.8,  # Gemini errou a estimativa
                end=6.0,
                accent_color="pink",
            )
        ],
        visual_cues=[
            VisualAssetCue(
                asset_id="meme_erro",
                kind="image",
                start=1.0,  # Gemini errou a estimativa
                end=3.0,
                position="pip_top_right",
                anchor_text="deu um erro",
            )
        ],
        camera_cues=[
            CameraEffectCue(
                kind="snap_zoom",
                start=4.0,
                end=5.0,
                anchor_text="bizarro",
            )
        ],
        retro_windows=[
            RetroWindowCue(
                style="win95",
                title="bug.exe",
                text="Erro no código!",
                start=2.0,
                end=4.0,
                anchor_text="no codigo",  # sem acento deve casar com "código"
            )
        ],
        audio_cues=[
            AudioAssetCue(asset_id="sfx_pop", kind="sfx", start=1.0, volume_db=-6.0),
        ],
    )

    snapped = snap_impact_cues_to_words(plan, words)
    # "deu um erro" -> 7.4 - 5.0 = 2.4s
    assert snapped.visual_cues[0].start == 2.4
    assert snapped.audio_cues[0].start == 2.4
    # "bizarro" -> 8.2 - 5.0 = 3.2s
    assert snapped.text_overlays[0].start == 3.2
    assert snapped.camera_cues[0].start == 3.2
    # "no código" -> 8.9 - 5.0 = 3.9s
    assert snapped.retro_windows[0].start == 3.9


def test_snap_drops_orphaned_cues_when_anchor_was_cut_out_and_matches_pre_replacement() -> None:
    words = [
        WordTimestamp(word="Moro", start=1.0, end=1.3),
        WordTimestamp(word="em", start=1.3, end=1.5),
        WordTimestamp(word="Isara", start=1.5, end=2.0),
        # Segmento cortado (10.0 -> 14.0 não está em segments)
        WordTimestamp(word="programo", start=11.0, end=11.5),
        WordTimestamp(word="C", start=11.5, end=11.7),
        WordTimestamp(word="Sharp", start=11.7, end=12.1),
    ]
    plan = EditPlan(
        summary_pt="Teste descarte de cues órfãos",
        segments=[CutSegment(start=0.0, end=5.0)],
        subtitle_replacements=[SubtitleReplacement(wrong="Isara", correct="Içara")],
        text_overlays=[
            TextOverlayCue(
                text="C# & JavaScript",
                kind="impact_word",
                start=2.5,
                end=4.0,
                anchor_text="C Sharp",
            ),
            TextOverlayCue(
                text="IÇARA",
                kind="impact_word",
                start=0.5,
                end=2.0,
                anchor_text="Isara",  # pré-replacement, mas presente no segmento mantido
            ),
        ],
        audio_cues=[
            AudioAssetCue(asset_id="sfx_orphan", kind="sfx", start=2.5, volume_db=-8.0),
            AudioAssetCue(asset_id="sfx_kept", kind="sfx", start=0.5, volume_db=-8.0),
        ],
    )

    snapped = snap_impact_cues_to_words(plan, words)
    # "C Sharp" foi cortado -> overlay e SFX pareado são descartados
    assert len(snapped.text_overlays) == 1
    assert snapped.text_overlays[0].text == "IÇARA"
    assert snapped.text_overlays[0].start == 1.5
    assert len(snapped.audio_cues) == 1
    assert snapped.audio_cues[0].asset_id == "sfx_kept"
    assert snapped.audio_cues[0].start == 1.5
