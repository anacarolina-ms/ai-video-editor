"""Testes unitários para EphemeralMediaServer e RemotionRenderer."""

from __future__ import annotations

import struct
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from assets_manager import AssetsManager
from config import Settings
from models import (
    CutSegment,
    EditPlan,
    FramingConfig,
    IntroCardConfig,
    MotionGraphicCue,
    SubtitleConfig,
    SubtitleReplacement,
    Transcript,
    TranscriptSegment,
    VideoMetadata,
    WordTimestamp,
)
from renderers.base import BaseVideoRenderer, ProgressCallback, RenderRequest, RenderResult
from renderers.factory import create_renderer
from renderers.font_inspector import discover_brand_fonts, read_font_os2_metrics
from renderers.media_server import EphemeralMediaServer
from renderers.remotion_renderer import (
    RemotionRenderer,
    build_remotion_cli_args,
    build_remotion_props,
)


def _dummy_settings(tmp_path: Path, *, fallback: bool = True) -> Settings:
    return Settings(
        telegram_bot_token="test",
        allowed_user_id=1,
        gemini_api_key="test",
        gemini_model="auto",
        whisper_model="small",
        whisper_device="cpu",
        whisper_language="pt",
        use_nvenc=False,
        google_drive_credentials_file=tmp_path / "credentials.json",
        google_drive_token_file=tmp_path / "token.json",
        google_drive_output_folder_id=None,
        local_assets_dir=None,
        auto_cleanup_temp=True,
        log_level="INFO",
        watermark_text="by creator",
        brand_terminal_handle="creator@dev",
        render_engine="remotion",
        render_fallback_to_ffmpeg=fallback,
        remotion_concurrency="50%",
        base_dir=tmp_path,
        temp_dir=tmp_path / "temp",
        temp_raw_dir=tmp_path / "temp" / "raw",
        temp_previews_dir=tmp_path / "temp" / "previews",
        temp_final_dir=tmp_path / "temp" / "final",
        temp_projects_dir=tmp_path / "temp" / "projects",
        assets_dir=tmp_path / "assets",
        assets_sources_file=tmp_path / "assets_sources.json",
    )


def test_ephemeral_media_server_serves_range_and_blocks_unregistered(tmp_path: Path) -> None:
    sample = tmp_path / "sample.mp4"
    sample.write_bytes(b"0123456789ABCDEF")

    with EphemeralMediaServer() as server:
        url = server.register(sample)

        # Full GET -> 200
        with urllib.request.urlopen(url) as resp:
            assert resp.status == 200
            assert resp.headers.get("Accept-Ranges") == "bytes"
            assert resp.headers.get("Access-Control-Allow-Origin") == "*"
            assert resp.read() == b"0123456789ABCDEF"

        # Range GET -> 206
        req = urllib.request.Request(url, headers={"Range": "bytes=4-9"})
        with urllib.request.urlopen(req) as resp:
            assert resp.status == 206
            assert resp.headers.get("Content-Range") == "bytes 4-9/16"
            assert resp.read() == b"456789"

        # Unregistered / traversal attempt -> 404
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            urllib.request.urlopen(f"{server.base_url}/../secret.txt")
        assert exc_info.value.code == 404


def test_build_remotion_cli_args_720p_and_4k(tmp_path: Path) -> None:
    out_720 = tmp_path / "preview.mp4"
    out_4k = tmp_path / "final.mp4"
    props = tmp_path / "props.json"

    args_720 = build_remotion_cli_args(
        npx_bin="npx.cmd",
        entry_point="src/index.ts",
        output_path=out_720,
        props_path=props,
        quality="preview_720p",
        concurrency="50%",
    )
    assert "--scale=0.6666666666666666" in args_720
    assert "--crf=28" in args_720
    assert "--concurrency=50%" in args_720

    args_4k = build_remotion_cli_args(
        npx_bin="npx.cmd",
        entry_point="src/index.ts",
        output_path=out_4k,
        props_path=props,
        quality="final_4k",
        concurrency="50%",
    )
    assert "--scale=2" in args_4k
    assert "--crf=18" in args_4k


def test_build_remotion_props_remaps_words_and_alternates_zoom(tmp_path: Path) -> None:
    settings = _dummy_settings(tmp_path)
    settings.ensure_directories()
    video_file = tmp_path / "raw.mp4"
    video_file.write_bytes(b"fake-video")

    assets_manager = AssetsManager(settings)
    words = [
        WordTimestamp(word="ola", start=0.5, end=1.0),
        WordTimestamp(word="remocao", start=5.5, end=6.0),
        WordTimestamp(word="teste", start=6.2, end=6.8),
    ]
    plan = EditPlan(
        summary_pt="Teste",
        segments=[
            CutSegment(start=0.0, end=2.0),
            CutSegment(start=5.0, end=8.0),
        ],
        framing=FramingConfig(aspect_ratio="9:16", alternate_cut_zoom=True),
        subtitles=SubtitleConfig(enabled=True, style="reels_yellow", accent_color="pink"),
        subtitle_replacements=[SubtitleReplacement(wrong="remocao", correct="Remotion")],
        intro_card=IntroCardConfig(enabled=True, style="terminal_dark", text="hello world"),
        motion_cues=[
            MotionGraphicCue(
                kind="doodle_arrow_curved",
                start=1.0,
                end=2.5,
                position="top_right",
                accent_color="pink",
            )
        ],
    )
    request = RenderRequest(
        project_id="proj-test",
        input_video=video_file,
        output_video=tmp_path / "out.mp4",
        metadata=VideoMetadata(width=1920, height=1080, duration=10.0, fps=30.0),
        plan=plan,
        words=words,
        quality="preview_720p",
        watermark_text="by creator",
    )

    with EphemeralMediaServer() as server:
        props = build_remotion_props(
            request=request,
            server=server,
            settings=settings,
            assets_manager=assets_manager,
        )

    assert props["width"] == 1080
    assert props["height"] == 1920
    assert props["durationInFrames"] == 150  # 5.0s * 30fps
    assert len(props["segments"]) == 2
    assert props["segments"][0]["zoom"] == 1.0
    assert props["segments"][1]["zoom"] == 1.07
    assert [w["text"] for w in props["words"]] == ["ola", "Remotion", "teste"]
    assert props["words"][1]["startMs"] == 2500  # 5.5s - 3.0s cut gap
    assert props["introCard"]["enabled"] is True
    assert props["watermarkText"] == "by creator"
    assert len(props["motionCues"]) == 1
    assert props["motionCues"][0]["kind"] == "doodle_arrow_curved"


class _StubFallbackRenderer(BaseVideoRenderer):
    name = "ffmpeg"

    async def render(
        self,
        request: RenderRequest,
        *,
        progress_callback: ProgressCallback | None = None,
    ) -> RenderResult:
        request.output_video.write_bytes(b"fallback-mp4")
        if progress_callback:
            await progress_callback(100)
        return RenderResult(
            output_path=request.output_video,
            engine_used="ffmpeg",
            width=1280,
            height=720,
            used_fallback=False,
        )


@pytest.mark.asyncio
async def test_remotion_renderer_falls_back_to_ffmpeg_on_failure(tmp_path: Path) -> None:
    settings = _dummy_settings(tmp_path, fallback=True)
    settings.ensure_directories()
    video_file = tmp_path / "raw.mp4"
    video_file.write_bytes(b"fake")

    assets_manager = AssetsManager(settings)
    fallback = _StubFallbackRenderer()
    # base_dir=tmp_path has no remotion/node_modules, so Remotion fails immediately
    renderer = RemotionRenderer(settings, assets_manager, fallback_renderer=fallback)

    request = RenderRequest(
        project_id="proj-fallback",
        input_video=video_file,
        output_video=tmp_path / "out.mp4",
        metadata=VideoMetadata(width=1920, height=1080, duration=5.0, fps=30.0),
        plan=EditPlan(summary_pt="Fallback test", segments=[CutSegment(start=0.0, end=5.0)]),
        words=[],
        quality="preview_720p",
    )

    result = await renderer.render(request)
    assert result.engine_used == "ffmpeg"
    assert result.used_fallback is True
    assert result.output_path.read_bytes() == b"fallback-mp4"


def test_create_renderer_factory_selects_engine_and_fallback(tmp_path: Path) -> None:
    settings = _dummy_settings(tmp_path, fallback=True)
    settings.ensure_directories()
    assets_manager = AssetsManager(settings)

    # Sem remotion/node_modules em tmp_path e fallback=True -> retorna FFmpegRenderer
    renderer = create_renderer(settings, assets_manager)
    assert renderer.name == "ffmpeg"


def _make_synthetic_ttf(weight: int, *, italic: bool = False) -> bytes:
    """Constrói um arquivo SFNT/TTF mínimo contendo apenas a tabela OS/2."""
    header = struct.pack(">IHHHH", 0x00010000, 1, 16, 0, 0)
    os2_offset = 12 + 16
    os2_data = bytearray(68)
    struct.pack_into(">HhH", os2_data, 0, 4, 500, weight)
    if italic:
        struct.pack_into(">H", os2_data, 62, 0x0001)
    table_record = struct.pack(">4sIII", b"OS/2", 0, os2_offset, len(os2_data))
    return header + table_record + bytes(os2_data)


def test_font_inspector_reads_os2_weights_and_styles(tmp_path: Path) -> None:
    fonts_dir = tmp_path / "01_Fontes"
    fonts_dir.mkdir(parents=True)

    vt = fonts_dir / "VT323-Regular.ttf"
    vt.write_bytes(_make_synthetic_ttf(400))

    mont_reg = fonts_dir / "Montserrat-Regular.ttf"
    mont_reg.write_bytes(_make_synthetic_ttf(400))

    mont_bold = fonts_dir / "Montserrat-Bold.ttf"
    mont_bold.write_bytes(_make_synthetic_ttf(700))

    playfair_it = fonts_dir / "PlayfairDisplay-Italic.ttf"
    playfair_it.write_bytes(_make_synthetic_ttf(600, italic=True))

    assert read_font_os2_metrics(vt) == (400, "normal")
    assert read_font_os2_metrics(mont_bold) == (700, "normal")
    assert read_font_os2_metrics(playfair_it) == (600, "italic")

    fonts, weights_map = discover_brand_fonts(tmp_path, lambda p: f"http://local/{p.name}")
    assert weights_map == {
        "Montserrat": [400, 700],
        "Playfair Display": [600],
        "VT323": [400],
    }
    assert len(fonts) == 4
