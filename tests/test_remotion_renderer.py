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
    AssetItem,
    CameraEffectCue,
    CutSegment,
    EditPlan,
    FramedCardLayoutConfig,
    FramedCardOverride,
    FramingConfig,
    IntroCardConfig,
    MediaGridCue,
    MotionGraphicCue,
    RetroWindowCue,
    SubtitleConfig,
    SubtitleReplacement,
    SubtitleStyleOverride,
    TextOverlayCue,
    Transcript,
    TranscriptSegment,
    VideoMetadata,
    VisualAssetCue,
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
    assert "--timeout=90000" in args_720
    assert "--concurrency=50%" in args_720

    args_4k = build_remotion_cli_args(
        npx_bin="npx.cmd",
        entry_point="src/index.ts",
        output_path=out_4k,
        props_path=props,
        quality="final_4k",
        concurrency="50%",
        gl_backend="swangle",
    )
    assert "--scale=2" in args_4k
    assert "--crf=18" in args_4k
    assert "--gl=swangle" in args_4k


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
        intro_card=IntroCardConfig(enabled=True, style="terminal_dark", text="hello world", show_watermark=True),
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


def test_build_remotion_props_maps_viral_effects(tmp_path: Path) -> None:
    settings = _dummy_settings(tmp_path)
    settings.ensure_directories()
    video_file = tmp_path / "raw.mp4"
    video_file.write_bytes(b"fake-video")

    overlays_dir = settings.assets_dir / "04_Overlays"
    overlays_dir.mkdir(parents=True, exist_ok=True)
    meme_file = overlays_dir / "meme_cat.png"
    meme_file.write_bytes(b"fake-png")

    assets_manager = AssetsManager(settings)
    meme_id = "image_meme_cat"
    assets_manager._save_catalog(
        [
            AssetItem(
                asset_id=meme_id,
                name="meme_cat",
                category="image",
                local_path=str(meme_file),
                folder_name="04_Overlays",
            )
        ]
    )

    plan = EditPlan(
        summary_pt="Teste efeitos virais",
        segments=[
            CutSegment(start=0.0, end=2.0, camera_motion="snap_zoom"),
            CutSegment(start=2.0, end=4.0, camera_motion="snap_zoom"),
            CutSegment(start=4.0, end=7.0, camera_motion="slow_push_in"),
        ],
        camera_cues=[
            CameraEffectCue(kind="snap_zoom", start=0.5, end=1.5, target_scale=1.15),
        ],
        visual_cues=[
            VisualAssetCue(
                asset_id=meme_id,
                kind="image",
                start=1.0,
                end=3.0,
                position="pip_top_right",
                scale_ratio=0.3,
                border_style="white_rounded",
                animate_pop=True,
            ),
        ],
        retro_windows=[
            RetroWindowCue(
                style="win95",
                title="alerta.exe",
                text="Modo viral ativado!",
                start=2.0,
                end=5.0,
                position="top_left",
                icon="warning",
                accent_color="pink",
            )
        ],
    )
    request = RenderRequest(
        project_id="proj-viral",
        input_video=video_file,
        output_video=tmp_path / "out.mp4",
        metadata=VideoMetadata(width=1920, height=1080, duration=7.0, fps=30.0),
        plan=plan,
        words=[],
        quality="preview_720p",
    )

    class _StubServer:
        def register(self, path: Path) -> str:
            return f"http://127.0.0.1:9999/{path.name}"

    props = build_remotion_props(
        request=request,
        server=_StubServer(),  # type: ignore[arg-type]
        settings=settings,
        assets_manager=assets_manager,
    )

    # Snap zoom alternates 1.0 -> 1.15 -> 1.0; slow push-in pushes 1.0 -> 1.05
    assert props["segments"][0]["cameraMotion"] == "snap_zoom"
    assert props["segments"][0]["zoomFrom"] == 1.0
    assert props["segments"][0]["zoomTo"] == 1.15
    assert props["segments"][1]["zoomFrom"] == 1.15
    assert props["segments"][1]["zoomTo"] == 1.0
    assert props["segments"][2]["cameraMotion"] == "slow_push_in"
    assert props["segments"][2]["zoomFrom"] == 1.0
    assert props["segments"][2]["zoomTo"] == 1.05

    assert len(props["cameraCues"]) == 1
    assert props["cameraCues"][0]["kind"] == "snap_zoom"
    assert props["cameraCues"][0]["targetScale"] == 1.15

    assert len(props["visualCues"]) == 1
    assert props["visualCues"][0]["mode"] == "pip_top_right"
    assert props["visualCues"][0]["borderStyle"] == "white_rounded"
    assert props["visualCues"][0]["animatePop"] is True

    assert len(props["retroWindows"]) == 1
    assert props["retroWindows"][0]["style"] == "win95"
    assert props["retroWindows"][0]["title"] == "alerta.exe"
    assert props["retroWindows"][0]["text"] == "Modo viral ativado!"
    assert props["retroWindows"][0]["icon"] == "warning"


def test_build_remotion_props_aligns_impact_and_pip_without_double_remap(tmp_path: Path) -> None:
    """Regressão: com jump cuts, impact_word e PiP devem casar exatamente com words[] da legenda."""
    settings = _dummy_settings(tmp_path)
    settings.ensure_directories()
    video_file = tmp_path / "raw.mp4"
    video_file.write_bytes(b"fake-video")

    meme_file = settings.assets_dir / "meme.png"
    meme_file.write_bytes(b"fake-png")
    assets_manager = AssetsManager(settings)
    assets_manager._save_catalog(
        [
            AssetItem(
                asset_id="image_meme",
                name="meme",
                category="image",
                local_path=str(meme_file),
            )
        ]
    )

    # Gap de 6s entre 2.0s e 8.0s removido pelo jump cut
    words = [
        WordTimestamp(word="Começo", start=0.5, end=1.0),
        WordTimestamp(word="incrível", start=8.6, end=9.2),
        WordTimestamp(word="mesmo", start=9.2, end=9.6),
    ]
    plan = EditPlan(
        summary_pt="Teste regressão double remap",
        segments=[
            CutSegment(start=0.0, end=2.0),   # edited: 0.0 -> 2.0
            CutSegment(start=8.0, end=10.5),  # edited: 2.0 -> 4.5 (shift -6.0s)
        ],
        text_overlays=[
            TextOverlayCue(
                text="INCRÍVEL",
                kind="impact_word",
                start=1.0,
                end=2.0,
                accent_color="pink",
            )
        ],
        visual_cues=[
            VisualAssetCue(
                asset_id="image_meme",
                kind="image",
                start=1.0,
                end=2.5,
                position="pip_top_right",
                anchor_text="incrível",
            )
        ],
    )
    request = RenderRequest(
        project_id="proj-sync",
        input_video=video_file,
        output_video=tmp_path / "out.mp4",
        metadata=VideoMetadata(width=1920, height=1080, duration=11.0, fps=30.0),
        plan=plan,
        words=words,
        quality="preview_720p",
    )

    class _StubServer:
        def register(self, path: Path) -> str:
            return f"http://127.0.0.1:9999/{path.name}"

    props = build_remotion_props(
        request=request,
        server=_StubServer(),  # type: ignore[arg-type]
        settings=settings,
        assets_manager=assets_manager,
    )

    # Na legenda colorida, "incrível" começa em 8.6 - 6.0 = 2.6s (2600ms)
    caption_word = next(w for w in props["words"] if w["text"] == "incrível")
    assert caption_word["startMs"] == 2600
    assert props["textOverlays"][0]["startSec"] == 2.6
    assert props["visualCues"][0]["startSec"] == 2.6


def test_build_remotion_props_maps_framed_card_and_collage_stickers(tmp_path: Path) -> None:
    settings = _dummy_settings(tmp_path)
    settings.ensure_directories()
    video_file = tmp_path / "raw.mp4"
    video_file.write_bytes(b"fake-video")

    sticker_file = settings.assets_dir / "sticker1.png"
    sticker_file.write_bytes(b"fake-png")
    assets_manager = AssetsManager(settings)
    assets_manager._save_catalog(
        [
            AssetItem(
                asset_id="image_sticker1",
                name="sticker1",
                category="image",
                local_path=str(sticker_file),
            )
        ]
    )

    plan = EditPlan(
        summary_pt="Teste card flutuante com colagem lateral",
        segments=[CutSegment(start=0.0, end=6.0)],
        framing=FramingConfig(aspect_ratio="9:16"),
        framed_card=FramedCardLayoutConfig(
            enabled=True,
            background_preset="hot_pink",
            card_width_ratio=0.76,
            card_radius=24,
            top_headline="sua perspectiva é o diferencial",
            bottom_tagline="seja o protagonista",
            text_color="white",
            font_name="Inter",
        ),
        visual_cues=[
            VisualAssetCue(
                asset_id="image_sticker1",
                kind="image",
                start=1.0,
                end=3.0,
                position="side_left_upper",
                scale_ratio=0.22,
                border_style="collage_sticker",
                animate_pop=True,
            )
        ],
    )
    request = RenderRequest(
        project_id="proj-framed-card",
        input_video=video_file,
        output_video=tmp_path / "out.mp4",
        metadata=VideoMetadata(width=1080, height=1920, duration=6.0, fps=30.0),
        plan=plan,
        words=[],
        quality="preview_720p",
    )

    class _StubServer:
        def register(self, path: Path) -> str:
            return f"http://127.0.0.1:9999/{path.name}"

    props = build_remotion_props(
        request=request,
        server=_StubServer(),  # type: ignore[arg-type]
        settings=settings,
        assets_manager=assets_manager,
    )

    assert props["framedCard"]["enabled"] is True
    assert props["framedCard"]["backgroundColor"] == "#FF007F"
    assert props["framedCard"]["cardWidthRatio"] == 0.76
    assert props["framedCard"]["cardRadius"] == 24
    assert props["framedCard"]["topHeadline"] == "sua perspectiva é o diferencial"
    assert props["framedCard"]["bottomTagline"] == "seja o protagonista"
    assert props["framedCard"]["textColor"] == "white"
    assert props["framedCard"]["fontName"] == "Inter"
    assert props["visualCues"][0]["mode"] == "side_left_upper"
    assert props["visualCues"][0]["borderStyle"] == "collage_sticker"
    assert props["visualCues"][0]["animatePop"] is True


def test_build_remotion_props_maps_text_case_and_subtitle_overrides(tmp_path: Path) -> None:
    settings = _dummy_settings(tmp_path)
    settings.ensure_directories()
    video_file = tmp_path / "raw.mp4"
    video_file.write_bytes(b"fake-video")
    assets_manager = AssetsManager(settings)

    plan = EditPlan(
        summary_pt="Teste troca de legendas por trecho",
        segments=[CutSegment(start=0.0, end=90.0)],
        subtitles=SubtitleConfig(
            enabled=True,
            style="reels_white",
            text_case="lowercase",
            accent_color="pink",
        ),
        subtitle_overrides=[
            SubtitleStyleOverride(
                start=31.0,
                end=60.0,
                style="word_by_word_thin",
                text_case="lowercase",
                font_name="Inter",
            )
        ],
    )
    request = RenderRequest(
        project_id="proj-sub-ov",
        input_video=video_file,
        output_video=tmp_path / "out.mp4",
        metadata=VideoMetadata(width=1080, height=1920, duration=90.0, fps=30.0),
        plan=plan,
        words=[],
        quality="preview_720p",
    )

    class _StubServer:
        def register(self, path: Path) -> str:
            return f"http://127.0.0.1:9999/{path.name}"

    props = build_remotion_props(
        request=request,
        server=_StubServer(),  # type: ignore[arg-type]
        settings=settings,
        assets_manager=assets_manager,
    )

    assert props["subtitles"]["textCase"] == "lowercase"
    assert len(props["subtitleOverrides"]) == 1
    assert props["subtitleOverrides"][0]["startSec"] == 31.0
    assert props["subtitleOverrides"][0]["endSec"] == 60.0
    assert props["subtitleOverrides"][0]["style"] == "word_by_word_thin"
    assert props["subtitleOverrides"][0]["textCase"] == "lowercase"
    assert props["subtitleOverrides"][0]["fontName"] == "Inter"


def test_build_remotion_props_maps_widescreen_card_and_above_below_video(tmp_path: Path) -> None:
    settings = _dummy_settings(tmp_path)
    settings.ensure_directories()
    video_file = tmp_path / "raw.mp4"
    video_file.write_bytes(b"fake-video")

    img_file = settings.assets_dir / "meme.png"
    img_file.write_bytes(b"fake-png")
    assets_manager = AssetsManager(settings)
    assets_manager._save_catalog(
        [
            AssetItem(
                asset_id="image_meme",
                name="meme",
                category="image",
                local_path=str(img_file),
            )
        ]
    )

    plan = EditPlan(
        summary_pt="Teste 16:9 dentro de 9:16 com bordas coloridas e imagens acima/abaixo",
        segments=[CutSegment(start=0.0, end=8.0)],
        framing=FramingConfig(aspect_ratio="9:16"),
        framed_card=FramedCardLayoutConfig(
            enabled=True,
            card_aspect="widescreen_16x9",
            background_preset="hot_pink",
            card_width_ratio=1.0,
            card_radius=0,
        ),
        visual_cues=[
            VisualAssetCue(
                asset_id="image_meme",
                kind="image",
                start=1.0,
                end=3.0,
                position="above_video",
                scale_ratio=0.56,
                border_style="collage_sticker",
            ),
            VisualAssetCue(
                asset_id="image_meme",
                kind="image",
                start=4.0,
                end=6.0,
                position="below_video",
                scale_ratio=0.56,
                border_style="collage_sticker",
            ),
        ],
    )
    request = RenderRequest(
        project_id="proj-ws-card",
        input_video=video_file,
        output_video=tmp_path / "out.mp4",
        metadata=VideoMetadata(width=1920, height=1080, duration=8.0, fps=30.0),
        plan=plan,
        words=[],
        quality="preview_720p",
    )

    class _StubServer:
        def register(self, path: Path) -> str:
            return f"http://127.0.0.1:9999/{path.name}"

    props = build_remotion_props(
        request=request,
        server=_StubServer(),  # type: ignore[arg-type]
        settings=settings,
        assets_manager=assets_manager,
    )

    assert props["framedCard"]["enabled"] is True
    assert props["framedCard"]["cardAspect"] == "widescreen_16x9"
    assert props["framedCard"]["cardWidthRatio"] == 1.0
    assert props["visualCues"][0]["mode"] == "above_video"
    assert props["visualCues"][1]["mode"] == "below_video"


def test_build_remotion_props_maps_framed_card_overrides(tmp_path: Path) -> None:
    settings = _dummy_settings(tmp_path)
    settings.ensure_directories()
    video_file = tmp_path / "raw.mp4"
    video_file.write_bytes(b"fake-video")
    assets_manager = AssetsManager(settings)

    plan = EditPlan(
        summary_pt="Card flutuante 0-30s, faixa 16:9 31-60s",
        segments=[CutSegment(start=0.0, end=70.0)],
        framing=FramingConfig(aspect_ratio="9:16"),
        framed_card=FramedCardLayoutConfig(
            enabled=True,
            card_aspect="portrait_card",
            background_preset="hot_pink",
        ),
        framed_card_overrides=[
            FramedCardOverride(
                start=31.0,
                end=60.0,
                enabled=True,
                card_aspect="widescreen_16x9",
                background_preset="electric_purple",
                card_width_ratio=1.0,
                card_radius=0,
            )
        ],
    ).sanitized(video_duration=70.0)

    request = RenderRequest(
        project_id="proj-fco",
        input_video=video_file,
        output_video=tmp_path / "out.mp4",
        metadata=VideoMetadata(width=1080, height=1920, duration=70.0, fps=30.0),
        plan=plan,
        words=[],
        quality="preview_720p",
    )

    class _StubServer:
        def register(self, path: Path) -> str:
            return f"http://127.0.0.1:9999/{path.name}"

    props = build_remotion_props(
        request=request,
        server=_StubServer(),  # type: ignore[arg-type]
        settings=settings,
        assets_manager=assets_manager,
    )

    assert len(props["framedCardOverrides"]) == 1
    ov = props["framedCardOverrides"][0]
    assert ov["startSec"] == 31.0
    assert ov["endSec"] == 60.0
    assert ov["cardAspect"] == "widescreen_16x9"
    assert ov["backgroundColor"] == "#7B2CBF"
    assert ov["cardWidthRatio"] == 1.0
    assert ov["cardRadius"] == 0


def test_build_remotion_props_maps_media_grids(tmp_path: Path) -> None:
    settings = _dummy_settings(tmp_path)
    settings.ensure_directories()
    video_file = tmp_path / "raw.mp4"
    video_file.write_bytes(b"fake-video")

    img1 = settings.assets_dir / "img1.png"
    img2 = settings.assets_dir / "img2.png"
    clip3 = settings.assets_dir / "clip3.mp4"
    img1.write_bytes(b"png1")
    img2.write_bytes(b"png2")
    clip3.write_bytes(b"mp4")

    assets_manager = AssetsManager(settings)
    assets_manager._save_catalog(
        [
            AssetItem(asset_id="img_1", name="img1", category="image", local_path=str(img1)),
            AssetItem(asset_id="img_2", name="img2", category="image", local_path=str(img2)),
            AssetItem(asset_id="vid_3", name="clip3", category="overlay", local_path=str(clip3)),
        ]
    )

    plan = EditPlan(
        summary_pt="Teste grade 3x1 centralizada",
        segments=[CutSegment(start=0.0, end=10.0)],
        media_grids=[
            MediaGridCue(
                asset_ids=["img_1", "img_2", "vid_3", "inexistente"],
                columns=3,
                rows=1,
                start=2.0,
                end=5.0,
                position="center",
                gap=12,
                border_style="white_rounded",
                stagger_pop=True,
            )
        ],
    ).sanitized(video_duration=10.0, valid_asset_ids={"img_1", "img_2", "vid_3"})

    request = RenderRequest(
        project_id="proj-grid",
        input_video=video_file,
        output_video=tmp_path / "out.mp4",
        metadata=VideoMetadata(width=1080, height=1920, duration=10.0, fps=30.0),
        plan=plan,
        words=[],
        quality="preview_720p",
    )

    class _StubServer:
        def register(self, path: Path) -> str:
            return f"http://127.0.0.1:9999/{path.name}"

    props = build_remotion_props(
        request=request,
        server=_StubServer(),  # type: ignore[arg-type]
        settings=settings,
        assets_manager=assets_manager,
    )

    assert len(props["mediaGrids"]) == 1
    g = props["mediaGrids"][0]
    assert g["columns"] == 3
    assert g["rows"] == 1
    assert g["position"] == "center"
    assert g["gap"] == 12
    assert g["borderStyle"] == "white_rounded"
    assert [it["kind"] for it in g["items"]] == ["image", "image", "video"]
