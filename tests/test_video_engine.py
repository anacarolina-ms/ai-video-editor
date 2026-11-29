"""Testes unitários para construção do comando FFmpeg e escape de caminhos no Windows."""

from __future__ import annotations

from pathlib import Path

from models import (
    AudioAssetCue,
    AudioPolishConfig,
    ColorGradeConfig,
    CutSegment,
    EditPlan,
    FramingConfig,
    SubtitleConfig,
    VideoMetadata,
    VisualAssetCue,
)
from video_engine import (
    build_ffmpeg_command,
    compute_target_resolution,
    escape_ffmpeg_filter_path,
)


def test_escape_ffmpeg_filter_path_handles_windows_drive_colon() -> None:
    escaped = escape_ffmpeg_filter_path(Path("C:/dev/editor/temp/previews/test.ass"))
    assert "\\:" in escaped
    assert "\\" not in escaped.replace("\\:", "").replace("\\'", "")


def test_compute_target_resolution_720p_and_4k() -> None:
    meta_1080p = VideoMetadata(width=1920, height=1080, duration=30.0)
    assert compute_target_resolution(meta_1080p, "9:16", "preview_720p") == (720, 1280)
    assert compute_target_resolution(meta_1080p, "9:16", "final_4k") == (2160, 3840)
    assert compute_target_resolution(meta_1080p, "16:9", "final_4k") == (3840, 2160)


def test_build_ffmpeg_command_includes_concat_crop_subtitles_and_assets(tmp_path: Path) -> None:
    raw = tmp_path / "raw.mp4"
    out = tmp_path / "out.mp4"
    sub = tmp_path / "subs.ass"
    sfx = tmp_path / "whoosh.mp3"
    ov = tmp_path / "sparkle.mp4"

    meta = VideoMetadata(width=1920, height=1080, duration=20.0, has_audio=True)
    plan = EditPlan(
        summary_pt="Reels com jump cut, overlay e SFX",
        segments=[
            CutSegment(start=1.0, end=5.0),
            CutSegment(start=8.0, end=14.0),
        ],
        subtitles=SubtitleConfig(enabled=True, style="reels_yellow"),
        framing=FramingConfig(aspect_ratio="9:16", crop_mode="center", zoom=1.05),
        audio_cues=[AudioAssetCue(asset_id="sfx_1", kind="sfx", start=3.8, volume_db=-6.0)],
        visual_cues=[VisualAssetCue(asset_id="ov_1", kind="overlay", start=0.5, end=2.5, chroma_key="0x000000")],
    )

    cmd = build_ffmpeg_command(
        input_video=raw,
        output_video=out,
        meta=meta,
        plan=plan,
        quality="preview_720p",
        subtitle_path=sub,
        resolved_visuals=[(plan.visual_cues[0], ov)],
        resolved_audios=[(plan.audio_cues[0], sfx)],
        use_nvenc=False,
    )

    joined = " ".join(cmd)
    assert "concat=n=2:v=1:a=1" in joined
    assert "scale=720:1280" in joined
    assert "colorkey=0x000000" in joined
    assert "amix=inputs=2" in joined
    assert "ass='" in joined
    assert "-preset ultrafast" in joined
    assert "-crf 28" in joined


def test_build_ffmpeg_command_includes_lofi_grade_grain_voice_polish_and_alternate_zoom(tmp_path: Path) -> None:
    meta = VideoMetadata(width=1920, height=1080, duration=20.0, has_audio=True)
    plan = EditPlan(
        summary_pt="Clean Lo-Fi 16:9 com voz tratada e zoom alternado",
        segments=[
            CutSegment(start=0.0, end=5.0),
            CutSegment(start=6.0, end=12.0),
        ],
        framing=FramingConfig(aspect_ratio="16:9", alternate_cut_zoom=True),
        color_grade=ColorGradeConfig(preset="clean_lofi", film_grain_35mm=True),
        audio_polish=AudioPolishConfig(warm_voice_eq=True, smooth_compressor=True),
    )

    cmd = build_ffmpeg_command(
        input_video=tmp_path / "in.mp4",
        output_video=tmp_path / "out.mp4",
        meta=meta,
        plan=plan,
        quality="final_4k",
    )
    joined = " ".join(cmd)
    assert "curves=all=" in joined
    assert "noise=alls=4:allf=t+u" in joined
    assert "-progress pipe:1" in joined
    assert "equalizer=f=180" in joined
    assert "acompressor=" in joined
    assert "loudnorm=" in joined
    assert "crop=w='iw/1.070'" in joined
    assert "-crf 18" in joined
