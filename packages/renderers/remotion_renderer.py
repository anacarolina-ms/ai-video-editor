"""Adapter Remotion (React/TypeScript) com fallback opcional para FFmpeg."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
import time
from pathlib import Path
from typing import Any

from assets_manager import AssetsManager
from config import Settings
from models import EditPlan, VideoMetadata
from renderers.base import BaseVideoRenderer, ProgressCallback, RenderRequest, RenderResult
from renderers.font_inspector import discover_brand_fonts
from renderers.media_server import EphemeralMediaServer
from subtitle_builder import (
    apply_subtitle_replacements,
    remap_words_to_edited_timeline,
    snap_impact_cues_to_words,
)
from video_engine import generate_typewriter_wav

logger = logging.getLogger(__name__)

_PROGRESS_PCT_RE = re.compile(r"(\d{1,3})%")
_PROGRESS_FRAMES_RE = re.compile(r"Rendered\s+(\d+)/(\d+)", re.IGNORECASE)


def _find_npx() -> str | None:
    for candidate in ("npx.cmd", "npx"):
        found = shutil.which(candidate)
        if found:
            return found
    win_default = Path(r"C:\Program Files\nodejs\npx.cmd")
    if win_default.is_file():
        return str(win_default)
    return None


def _find_ffmpeg() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    winget_root = Path.home() / "AppData" / "Local" / "Microsoft" / "WinGet" / "Packages"
    if winget_root.exists():
        matches = list(winget_root.glob("Gyan.FFmpeg*/**/ffmpeg.exe"))
        if matches:
            return str(matches[0])
    return "ffmpeg"


_VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm"}
_VISUAL_POSITION_TO_MODE = {
    "fullscreen": "fullscreen",
    "pip_top_right": "pip_top_right",
    "pip_top_left": "pip_top_left",
    "pip_bottom_right": "pip_bottom_right",
    "pip_bottom_left": "pip_bottom_left",
    "side_left_upper": "side_left_upper",
    "side_right_upper": "side_right_upper",
    "side_left_lower": "side_left_lower",
    "side_right_lower": "side_right_lower",
    "above_video": "above_video",
    "below_video": "below_video",
    "top": "top_overlay",
    "bottom": "bottom_overlay",
    "center": "center_overlay",
}


def _find_keyboard_typing_wav(assets_manager: AssetsManager, assets_dir: Path) -> Path | None:
    """Resolve `quick-imac-keyboard.wav` via catálogo do AssetsManager (fallback para disco)."""
    asset_id = assets_manager.resolve_asset_id("quick-imac-keyboard")
    if asset_id:
        resolved = assets_manager.resolve_asset_path(asset_id)
        if resolved is not None and resolved.is_file():
            return resolved
    if not assets_dir.exists():
        return None
    for candidate in assets_dir.rglob("quick-imac-keyboard.wav"):
        if candidate.is_file():
            return candidate
    return None


def _find_watermark_sfx(assets_manager: AssetsManager, explicit_asset_id: str | None = None) -> Path | None:
    """Resolve o SFX sincronizado com a entrada do watermark (explícito ou assinatura retrô padrão)."""
    candidates = [
        explicit_asset_id,
        "sfx_8bit_gameboy_confirm",
        "sfx_8bit_coin_chime",
        "sfx_8bit_menu_blip",
        "whoosh",
    ]
    for name in candidates:
        if not name:
            continue
        asset_id = assets_manager.resolve_asset_id(name)
        if asset_id:
            resolved = assets_manager.resolve_asset_path(asset_id)
            if resolved is not None and resolved.is_file():
                return resolved
    return None


def compute_remotion_canvas(
    metadata: VideoMetadata,
    aspect_ratio: str,
) -> tuple[int, int]:
    """Retorna a resolução lógica base (1080p) da composição Remotion.

    O escalonamento para 720p (--scale=0.6667) ou 4K (--scale=2) é feito na CLI.
    """
    if aspect_ratio == "9:16":
        return 1080, 1920
    if aspect_ratio == "16:9":
        return 1920, 1080
    # original
    if metadata.height > metadata.width:
        return 1080, 1920
    return 1920, 1080


def build_remotion_cli_args(
    *,
    npx_bin: str,
    entry_point: str,
    output_path: Path,
    props_path: Path,
    quality: str,
    concurrency: str,
    gl_backend: str | None = None,
) -> list[str]:
    """Monta a lista segura de argumentos da CLI do Remotion (sem shell=True)."""
    is_4k = quality in {"final_4k", "4k"}
    scale = "2" if is_4k else "0.6666666666666666"
    crf = "18" if is_4k else "28"
    args = [
        npx_bin,
        "remotion",
        "render",
        entry_point,
        "MainVideo",
        str(output_path),
        f"--props={props_path}",
        "--codec=h264",
        f"--crf={crf}",
        f"--scale={scale}",
        "--pixel-format=yuv420p",
        "--timeout=90000",
        "--log=info",
    ]
    if gl_backend:
        args.append(f"--gl={gl_backend}")
    if concurrency:
        args.append(f"--concurrency={concurrency}")
    return args


def _build_segments_props(plan: EditPlan) -> tuple[list[dict[str, Any]], float]:
    segments_props: list[dict[str, Any]] = []
    timeline_cursor = 0.0
    prev_end_zoom = 1.0
    for idx, seg in enumerate(plan.segments):
        dur = max(0.05, seg.end - seg.start)
        seg_zoom = seg.zoom
        camera_motion = seg.camera_motion
        if camera_motion == "snap_zoom":
            if seg_zoom <= 1.001:
                seg_zoom = 1.15 if prev_end_zoom <= 1.05 else 1.0
            zoom_from, zoom_to = prev_end_zoom, seg_zoom
        elif camera_motion == "slow_push_in":
            zoom_from, zoom_to = seg_zoom, round(seg_zoom * 1.05, 4)
        else:
            if plan.framing.alternate_cut_zoom and seg_zoom <= 1.001:
                seg_zoom = 1.07 if idx % 2 == 1 else 1.0
            zoom_from = zoom_to = seg_zoom

        segments_props.append(
            {
                "sourceStart": round(seg.start, 4),
                "sourceEnd": round(seg.end, 4),
                "timelineStart": round(timeline_cursor, 4),
                "duration": round(dur, 4),
                "zoom": round(seg_zoom, 4),
                "cameraMotion": camera_motion,
                "zoomFrom": round(zoom_from, 4),
                "zoomTo": round(zoom_to, 4),
            }
        )
        prev_end_zoom = zoom_to
        timeline_cursor += dur

    return segments_props, max(0.5, timeline_cursor)


def _build_visual_cues_props(
    plan: EditPlan,
    *,
    total_duration: float,
    server: EphemeralMediaServer,
    assets_manager: AssetsManager,
    gif_overrides: dict[str, Path],
) -> list[dict[str, Any]]:
    visual_cues_props: list[dict[str, Any]] = []
    for cue in plan.visual_cues:
        asset_path = gif_overrides.get(cue.asset_id) or assets_manager.resolve_asset_path(cue.asset_id)
        if asset_path is None or not asset_path.is_file():
            continue
        is_video = asset_path.suffix.lower() in _VIDEO_EXTENSIONS
        visual_cues_props.append(
            {
                "url": server.register(asset_path),
                "kind": "video" if is_video else "image",
                "startSec": round(cue.start, 3),
                "endSec": round(min(total_duration, max(cue.start + 0.2, cue.end)), 3),
                "mode": _VISUAL_POSITION_TO_MODE.get(cue.position, "center_overlay"),
                "scale": cue.scale_ratio,
                "x": cue.x,
                "y": cue.y,
                "opacity": cue.opacity,
                "borderStyle": cue.border_style,
                "animatePop": cue.animate_pop,
            }
        )
    return visual_cues_props


def _build_media_grids_props(
    plan: EditPlan,
    *,
    total_duration: float,
    server: EphemeralMediaServer,
    assets_manager: AssetsManager,
    gif_overrides: dict[str, Path],
) -> list[dict[str, Any]]:
    media_grids_props: list[dict[str, Any]] = []
    for grid in plan.media_grids:
        resolved_items: list[dict[str, Any]] = []
        for aid in grid.asset_ids:
            asset_path = gif_overrides.get(aid) or assets_manager.resolve_asset_path(aid)
            if asset_path is None or not asset_path.is_file():
                continue
            resolved_items.append(
                {
                    "url": server.register(asset_path),
                    "kind": "video" if asset_path.suffix.lower() in _VIDEO_EXTENSIONS else "image",
                }
            )
        if not resolved_items:
            continue
        media_grids_props.append(
            {
                "items": resolved_items,
                "columns": grid.columns,
                "rows": grid.rows,
                "startSec": round(grid.start, 3),
                "endSec": round(min(total_duration, max(grid.start + 0.2, grid.end)), 3),
                "position": grid.position,
                "scaleRatio": grid.scale_ratio,
                "gap": grid.gap,
                "borderStyle": grid.border_style,
                "staggerPop": grid.stagger_pop,
            }
        )
    return media_grids_props


def _build_audio_props(
    plan: EditPlan,
    *,
    server: EphemeralMediaServer,
    assets_manager: AssetsManager,
    audio_overrides: dict[str, Path],
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    bgm_prop: dict[str, Any] | None = None
    sfx_props: list[dict[str, Any]] = []
    for audio_cue in plan.audio_cues:
        audio_path = audio_overrides.get(audio_cue.asset_id) or assets_manager.resolve_asset_path(audio_cue.asset_id)
        if audio_path is None or not audio_path.is_file():
            continue
        linear_vol = round(min(2.0, max(0.01, 10 ** (audio_cue.volume_db / 20.0))), 4)
        if audio_cue.kind == "bgm" and bgm_prop is None:
            bgm_prop = {"url": server.register(audio_path), "volume": linear_vol}
        else:
            asset_item = assets_manager.get_asset(audio_cue.asset_id)
            raw_dur = (
                (audio_cue.end - audio_cue.start)
                if audio_cue.end is not None and audio_cue.end > audio_cue.start
                else (asset_item.duration if asset_item and asset_item.duration else 2.5)
            )
            sfx_props.append(
                {
                    "url": server.register(audio_path),
                    "startSec": round(audio_cue.start, 3),
                    "durationSec": round(min(10.0, max(0.5, float(raw_dur) + 0.35)), 3),
                    "volume": linear_vol,
                }
            )
    return bgm_prop, sfx_props


def build_remotion_props(
    *,
    request: RenderRequest,
    server: EphemeralMediaServer,
    settings: Settings,
    assets_manager: AssetsManager,
    polished_audio_path: Path | None = None,
    typing_audio_path: Path | None = None,
    gif_mp4_overrides: dict[str, Path] | None = None,
    audio_wav_overrides: dict[str, Path] | None = None,
) -> dict[str, Any]:
    """Constrói o dicionário JSON de props consumido pela composição ``MainVideo``."""
    plan: EditPlan = request.plan
    metadata = request.metadata
    fps = max(24, min(60, round(metadata.fps or 30.0)))
    width, height = compute_remotion_canvas(metadata, plan.framing.aspect_ratio)

    segments_props, total_duration = _build_segments_props(plan)
    duration_in_frames = max(1, round(total_duration * fps))

    remapped_words = remap_words_to_edited_timeline(request.words, plan.segments)
    if plan.subtitle_replacements:
        remapped_words = apply_subtitle_replacements(remapped_words, plan.subtitle_replacements)

    words_props = [
        {
            "text": w.word,
            "startMs": max(0, round(w.start * 1000)),
            "endMs": max(1, round(w.end * 1000)),
        }
        for w in remapped_words
    ]

    snapped_plan = snap_impact_cues_to_words(plan, remapped_words, already_remapped=True)
    text_overlays_props = [
        {
            "text": ov.text,
            "kind": ov.kind,
            "fontName": ov.font_name,
            "outline": ov.outline,
            "startSec": round(ov.start, 3),
            "endSec": round(min(total_duration, max(ov.start + 0.2, ov.end)), 3),
            "position": ov.position,
            "accentColor": ov.accent_color,
        }
        for ov in snapped_plan.text_overlays
    ]

    gif_overrides = gif_mp4_overrides or {}
    visual_cues_props = _build_visual_cues_props(
        snapped_plan,
        total_duration=total_duration,
        server=server,
        assets_manager=assets_manager,
        gif_overrides=gif_overrides,
    )
    media_grids_props = _build_media_grids_props(
        snapped_plan,
        total_duration=total_duration,
        server=server,
        assets_manager=assets_manager,
        gif_overrides=gif_overrides,
    )

    motion_cues_props = [
        {
            "kind": mc.kind,
            "startSec": round(mc.start, 3),
            "endSec": round(min(total_duration, max(mc.start + 0.2, mc.end)), 3),
            "position": mc.position,
            "accentColor": mc.accent_color,
            "scale": mc.scale,
            "text": mc.text,
        }
        for mc in snapped_plan.motion_cues
    ]

    camera_cues_props = [
        {
            "kind": cc.kind,
            "startSec": round(cc.start, 3),
            "endSec": round(min(total_duration, max(cc.start + 0.2, cc.end)), 3),
            "targetScale": round(
                cc.target_scale if cc.target_scale is not None else (1.15 if cc.kind == "snap_zoom" else 1.05),
                4,
            ),
        }
        for cc in snapped_plan.camera_cues
    ]

    retro_windows_props = [
        {
            "style": rw.style,
            "title": rw.title,
            "text": rw.text,
            "startSec": round(rw.start, 3),
            "endSec": round(min(total_duration, max(rw.start + 0.3, rw.end)), 3),
            "position": rw.position,
            "icon": rw.icon,
            "accentColor": rw.accent_color,
            "scale": rw.scale,
        }
        for rw in snapped_plan.retro_windows
    ]

    bgm_prop, sfx_props = _build_audio_props(
        snapped_plan,
        server=server,
        assets_manager=assets_manager,
        audio_overrides=audio_wav_overrides or {},
    )

    keyboard_wav_path = _find_keyboard_typing_wav(assets_manager, settings.assets_dir)
    keyboard_typing_url = server.register(keyboard_wav_path) if keyboard_wav_path is not None else None

    intro_duration = min(plan.intro_card.duration, total_duration)
    intro_prop: dict[str, Any] = {
        "enabled": bool(plan.intro_card.enabled and plan.intro_card.text.strip()),
        "style": plan.intro_card.style,
        "text": plan.intro_card.text.strip(),
        "durationSec": round(intro_duration, 2),
        "brandHandle": settings.brand_terminal_handle,
    }
    if plan.intro_card.sound_style == "keyboard" and keyboard_typing_url is not None:
        intro_prop["typingAudioUrl"] = keyboard_typing_url
        intro_prop["isRealKeyboardAudio"] = True
    elif typing_audio_path and typing_audio_path.is_file():
        intro_prop["typingAudioUrl"] = server.register(typing_audio_path)
        intro_prop["isRealKeyboardAudio"] = False

    # 7. Fontes locais (lê pesos reais da tabela OS/2 de cada TTF/OTF)
    fonts_props, font_weights_map = discover_brand_fonts(settings.assets_dir, server.register)
    wm_raw = request.watermark_text or settings.watermark_text
    # Exibe a assinatura configurada apenas quando a toggle `show_watermark` estiver ativa
    watermark_text = wm_raw if plan.intro_card.show_watermark else ""
    watermark_sfx_path = (
        _find_watermark_sfx(assets_manager, plan.intro_card.watermark_sfx_asset_id)
        if watermark_text.strip()
        else None
    )

    props: dict[str, Any] = {
        "width": width,
        "height": height,
        "fps": fps,
        "durationInFrames": duration_in_frames,
        "sourceVideoUrl": server.register(request.input_video),
        "cropMode": plan.framing.crop_mode,
        "globalZoom": plan.framing.zoom,
        "colorPreset": plan.color_grade.preset,
        "filmGrain35mm": plan.color_grade.film_grain_35mm,
        "segments": segments_props,
        "words": words_props,
        "subtitles": {
            "enabled": plan.subtitles.enabled,
            "style": plan.subtitles.style,
            "fontName": plan.subtitles.font_name,
            "accentColor": plan.subtitles.accent_color,
            "textCase": plan.subtitles.text_case,
            "outline": plan.subtitles.outline,
            "highlightActiveWord": plan.subtitles.highlight_active_word,
            "maxWordsPerLine": plan.subtitles.max_words_per_line,
            "fontScale": plan.subtitles.font_scale,
        },
        "subtitleOverrides": [
            {
                "startSec": round(ov.start, 3),
                "endSec": round(min(total_duration, max(ov.start + 0.2, ov.end)), 3),
                "style": ov.style,
                "fontName": ov.font_name,
                "accentColor": ov.accent_color,
                "textCase": ov.text_case,
                "outline": ov.outline,
                "highlightActiveWord": ov.highlight_active_word,
                "maxWordsPerLine": ov.max_words_per_line,
                "fontScale": ov.font_scale,
            }
            for ov in plan.subtitle_overrides
        ],
        "introCard": intro_prop,
        "watermarkText": watermark_text,
        "textOverlays": text_overlays_props,
        "visualCues": visual_cues_props,
        "mediaGrids": media_grids_props,
        "motionCues": motion_cues_props,
        "cameraCues": camera_cues_props,
        "retroWindows": retro_windows_props,
        "framedCard": {
            "enabled": plan.framed_card.enabled,
            "backgroundColor": plan.framed_card.resolved_background_color(),
            "cardAspect": plan.framed_card.card_aspect,
            "cardWidthRatio": plan.framed_card.card_width_ratio,
            "cardRadius": plan.framed_card.card_radius,
            "topHeadline": plan.framed_card.top_headline,
            "bottomTagline": plan.framed_card.bottom_tagline,
            "textColor": plan.framed_card.text_color,
            "fontName": plan.framed_card.font_name,
        },
        "framedCardOverrides": [
            {
                "startSec": round(fco.start, 3),
                "endSec": round(min(total_duration, max(fco.start + 0.2, fco.end)), 3),
                "enabled": fco.enabled,
                "backgroundColor": fco.resolved_background_color(),
                "cardAspect": fco.card_aspect,
                "cardWidthRatio": fco.card_width_ratio,
                "cardRadius": fco.card_radius,
                "topHeadline": fco.top_headline,
                "bottomTagline": fco.bottom_tagline,
                "textColor": fco.text_color,
                "fontName": fco.font_name,
            }
            for fco in plan.framed_card_overrides
        ],
        "sfxCues": sfx_props,
        "fonts": fonts_props,
        "fontWeights": font_weights_map,
    }
    if polished_audio_path and polished_audio_path.is_file():
        props["polishedAudioUrl"] = server.register(polished_audio_path)
    if keyboard_typing_url is not None:
        props["keyboardTypingAudioUrl"] = keyboard_typing_url
    if watermark_sfx_path is not None:
        props["watermarkAudioUrl"] = server.register(watermark_sfx_path)
    if bgm_prop is not None:
        props["bgm"] = bgm_prop

    return props


class RemotionRenderer(BaseVideoRenderer):
    """Renderizador principal baseado em Remotion (React/TypeScript) + Chromium headless."""

    name = "remotion"

    def __init__(
        self,
        settings: Settings,
        assets_manager: AssetsManager,
        fallback_renderer: BaseVideoRenderer | None = None,
    ) -> None:
        self._settings = settings
        self._assets_manager = assets_manager
        self._fallback_renderer = fallback_renderer
        self._remotion_dir = settings.base_dir / "packages" / "remotion"

    def is_available(self) -> bool:
        return (
            _find_npx() is not None
            and (self._remotion_dir / "package.json").is_file()
            and (self._remotion_dir / "node_modules").is_dir()
        )

    async def _preprocess_voice_audio(
        self,
        request: RenderRequest,
        work_dir: Path,
    ) -> Path | None:
        """Pré-processa a trilha de voz cortada com EQ/compressor/loudnorm via FFmpeg."""
        polish = request.plan.audio_polish
        if not request.metadata.has_audio:
            return None
        if not (polish.warm_voice_eq or polish.smooth_compressor):
            return None

        ffmpeg_bin = _find_ffmpeg()
        out_wav = work_dir / f"voice_polished_{request.output_video.stem}.wav"

        filter_parts: list[str] = []
        concat_inputs: list[str] = []
        multi_seg = len(request.plan.segments) > 1
        for idx, seg in enumerate(request.plan.segments):
            seg_dur = max(0.05, seg.end - seg.start)
            fade_expr = ""
            if multi_seg and seg_dur > 0.08:
                fade_d = 0.018
                fade_out_st = max(0.0, seg_dur - fade_d)
                fade_expr = f",afade=t=in:st=0:d={fade_d:.3f},afade=t=out:st={fade_out_st:.3f}:d={fade_d:.3f}"
            filter_parts.append(
                f"[0:a]atrim=start={seg.start:.3f}:end={seg.end:.3f},asetpts=PTS-STARTPTS{fade_expr}[a{idx}]"
            )
            concat_inputs.append(f"[a{idx}]")

        if len(concat_inputs) > 1:
            filter_parts.append(
                f"{''.join(concat_inputs)}concat=n={len(concat_inputs)}:v=0:a=1[aconcat]"
            )
            current = "[aconcat]"
        else:
            current = "[a0]"

        voice_chain: list[str] = []
        if polish.warm_voice_eq:
            voice_chain.append(
                "highpass=f=75,equalizer=f=180:width_type=o:width=1.2:g=2.5,"
                "equalizer=f=3200:width_type=o:width=1.5:g=1.8"
            )
        if polish.smooth_compressor:
            voice_chain.append(
                "acompressor=threshold=-18dB:ratio=3:attack=15:release=180:makeup=2,"
                "loudnorm=I=-16:TP=-1.5:LRA=11"
            )

        filter_parts.append(f"{current}{','.join(voice_chain)}[aout]")
        cmd = [
            ffmpeg_bin,
            "-y",
            "-i",
            str(request.input_video),
            "-filter_complex",
            ";".join(filter_parts),
            "-map",
            "[aout]",
            "-ac",
            "2",
            "-ar",
            "48000",
            str(out_wav),
        ]

        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _, stderr = await proc.communicate()
        if proc.returncode != 0 or not out_wav.is_file():
            logger.warning(
                "Pré-processamento de voz FFmpeg falhou (code=%s); usando áudio original. %s",
                proc.returncode,
                stderr.decode("utf-8", errors="replace")[-300:],
            )
            return None
        return out_wav

    async def render(
        self,
        request: RenderRequest,
        *,
        progress_callback: ProgressCallback | None = None,
    ) -> RenderResult:
        base_w, base_h = compute_remotion_canvas(
            request.metadata,
            request.plan.framing.aspect_ratio,
        )
        scale_factor = 2.0 if request.quality == "final_4k" else (2.0 / 3.0)
        out_w = round(base_w * scale_factor)
        out_h = round(base_h * scale_factor)

        try:
            output = await self._render_with_remotion(request, progress_callback)
            return RenderResult(
                output_path=output,
                engine_used=self.name,
                width=out_w,
                height=out_h,
                used_fallback=False,
            )
        except Exception as exc:
            if self._settings.render_fallback_to_ffmpeg and self._fallback_renderer is not None:
                logger.warning(
                    "RemotionRenderer falhou (%s). Acionando fallback automático para FFmpegRenderer.",
                    exc,
                )
                fallback_res = await self._fallback_renderer.render(
                    request,
                    progress_callback=progress_callback,
                )
                return RenderResult(
                    output_path=fallback_res.output_path,
                    engine_used=fallback_res.engine_used,
                    width=fallback_res.width,
                    height=fallback_res.height,
                    used_fallback=True,
                )
            raise

    async def _prepare_gif_cues(
        self,
        request: RenderRequest,
        work_dir: Path,
    ) -> dict[str, Path]:
        """Converte GIFs animados de `visual_cues` para MP4 determinístico para `<OffthreadVideo>`."""
        overrides: dict[str, Path] = {}
        ffmpeg_bin = _find_ffmpeg()

        gif_targets: list[tuple[str, float]] = [
            (cue.asset_id, max(0.5, cue.end - cue.start + 0.5))
            for cue in request.plan.visual_cues
        ]
        for grid in request.plan.media_grids:
            g_dur = max(0.5, grid.end - grid.start + 0.5)
            for aid in grid.asset_ids:
                gif_targets.append((aid, g_dur))

        for idx, (asset_id, dur) in enumerate(gif_targets):
            if asset_id in overrides:
                continue
            asset_path = self._assets_manager.resolve_asset_path(asset_id)
            if asset_path is None or asset_path.suffix.lower() != ".gif" or not asset_path.is_file():
                continue

            out_mp4 = work_dir / f"gif_{idx}_{asset_path.stem[:24]}.mp4"
            cmd = [
                ffmpeg_bin,
                "-y",
                "-stream_loop",
                "-1",
                "-i",
                str(asset_path),
                "-t",
                f"{dur:.2f}",
                "-vf",
                "scale=trunc(iw/2)*2:trunc(ih/2)*2",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                str(out_mp4),
            ]
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            await proc.communicate()
            if proc.returncode == 0 and out_mp4.is_file():
                overrides[asset_id] = out_mp4
            else:
                logger.warning("Falha ao converter GIF %s para MP4; mantendo arquivo original.", asset_path.name)

        return overrides

    async def _prepare_audio_cues_wav(
        self,
        request: RenderRequest,
        work_dir: Path,
    ) -> dict[str, Path]:
        """Converte BGM/SFX em MP3/M4A para WAV limpo (sem capa MJPEG) para compatibilidade total no Chromium headless."""
        overrides: dict[str, Path] = {}
        ffmpeg_bin = _find_ffmpeg()
        edited_dur = max(0.5, request.plan.edited_duration)

        for idx, cue in enumerate(request.plan.audio_cues):
            if cue.asset_id in overrides:
                continue
            asset_path = self._assets_manager.resolve_asset_path(cue.asset_id)
            if asset_path is None or not asset_path.is_file():
                continue
            if asset_path.suffix.lower() == ".wav":
                continue

            out_wav = work_dir / f"audio_{idx}_{asset_path.stem[:24]}.wav"
            cmd = [ffmpeg_bin, "-y"]
            if cue.kind == "bgm":
                cmd.extend(["-stream_loop", "-1", "-i", str(asset_path), "-t", f"{edited_dur:.2f}"])
                af_parts: list[str] = []
                if cue.fade_in > 0:
                    af_parts.append(f"afade=t=in:st=0:d={cue.fade_in:.2f}")
                if cue.fade_out > 0 and edited_dur > cue.fade_out:
                    st_out = max(0.0, edited_dur - cue.fade_out)
                    af_parts.append(f"afade=t=out:st={st_out:.2f}:d={cue.fade_out:.2f}")
                if af_parts:
                    cmd.extend(["-af", ",".join(af_parts)])
            else:
                cmd.extend(["-i", str(asset_path)])

            cmd.extend(["-vn", "-ac", "2", "-ar", "48000", "-c:a", "pcm_s16le", str(out_wav)])
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            await proc.communicate()
            if proc.returncode == 0 and out_wav.is_file():
                overrides[cue.asset_id] = out_wav
            else:
                logger.warning("Falha ao converter áudio %s para WAV; mantendo arquivo original.", asset_path.name)

        return overrides

    async def _render_with_remotion(
        self,
        request: RenderRequest,
        progress_callback: ProgressCallback | None,
    ) -> Path:
        npx_bin = _find_npx()
        if npx_bin is None:
            raise RuntimeError("npx não encontrado no PATH para executar o Remotion.")
        if not (self._remotion_dir / "node_modules").is_dir():
            raise RuntimeError(
                f"Dependências do Remotion não instaladas em {self._remotion_dir / 'node_modules'}."
            )

        request.output_video.parent.mkdir(parents=True, exist_ok=True)
        work_dir = self._settings.temp_dir / f"remotion_job_{request.output_video.stem}"
        work_dir.mkdir(parents=True, exist_ok=True)

        polished_audio: Path | None = None
        typing_audio: Path | None = None
        props_path = work_dir / "props.json"

        try:
            polished_audio = await self._preprocess_voice_audio(request, work_dir)
            gif_overrides = await self._prepare_gif_cues(request, work_dir)
            audio_overrides = await self._prepare_audio_cues_wav(request, work_dir)
            if request.plan.intro_card.enabled and request.plan.intro_card.text.strip():
                typing_audio = work_dir / "intro_typing.wav"
                generate_typewriter_wav(request.plan.intro_card, typing_audio)

            with EphemeralMediaServer() as server:
                props = build_remotion_props(
                    request=request,
                    server=server,
                    settings=self._settings,
                    assets_manager=self._assets_manager,
                    polished_audio_path=polished_audio,
                    typing_audio_path=typing_audio,
                    gif_mp4_overrides=gif_overrides,
                    audio_wav_overrides=audio_overrides,
                )
                props_path.write_text(
                    json.dumps(props, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )

                env = os.environ.copy()
                # Garante que Chromium headless seja encontrado se baixado na raiz do repo
                root_browser_dir = self._settings.base_dir / ".remotion"
                if root_browser_dir.exists() and "REMOTION_CHROME_EXECUTABLE" not in env:
                    exe_matches = list(root_browser_dir.rglob("chrome-headless-shell.exe"))
                    if exe_matches:
                        env["REMOTION_CHROME_EXECUTABLE"] = str(exe_matches[0])

                # Tenta render padrão e, em caso de timeout de inicialização do Chromium (comum no Windows
                # logo após CUDA/Whisper), tenta novamente com --gl=swangle antes de cair para FFmpeg.
                gl_attempts: list[str | None] = [None, "swangle"]
                last_error: RuntimeError | None = None
                for attempt_idx, gl_backend in enumerate(gl_attempts, start=1):
                    cmd = build_remotion_cli_args(
                        npx_bin=npx_bin,
                        entry_point="src/index.ts",
                        output_path=request.output_video.resolve(),
                        props_path=props_path.resolve(),
                        quality=request.quality,
                        concurrency=self._settings.remotion_concurrency,
                        gl_backend=gl_backend,
                    )
                    logger.info(
                        "Iniciando Remotion render (%s, tentativa %d/%d): %s",
                        request.quality,
                        attempt_idx,
                        len(gl_attempts),
                        " ".join(cmd),
                    )
                    proc = await asyncio.create_subprocess_exec(
                        *cmd,
                        cwd=str(self._remotion_dir),
                        env=env,
                        stdout=asyncio.subprocess.PIPE,
                        stderr=asyncio.subprocess.STDOUT,
                    )

                    output_tail: list[str] = []
                    last_reported = -1

                    assert proc.stdout is not None
                    while True:
                        raw_line = await proc.stdout.readline()
                        if not raw_line:
                            break
                        line = raw_line.decode("utf-8", errors="replace").strip()
                        if not line:
                            continue
                        output_tail.append(line)
                        if len(output_tail) > 40:
                            output_tail.pop(0)

                        pct: int | None = None
                        frame_match = _PROGRESS_FRAMES_RE.search(line)
                        if frame_match:
                            cur, tot = int(frame_match.group(1)), int(frame_match.group(2))
                            if tot > 0:
                                pct = min(99, int((cur / tot) * 100))
                        else:
                            pct_match = _PROGRESS_PCT_RE.search(line)
                            if pct_match:
                                pct = min(99, int(pct_match.group(1)))

                        if pct is not None and progress_callback and pct != last_reported:
                            last_reported = pct
                            await progress_callback(pct)

                    return_code = await proc.wait()
                    if return_code == 0 and request.output_video.is_file():
                        if progress_callback:
                            await progress_callback(100)
                        return request.output_video

                    tail_text = "\n".join(output_tail[-30:])
                    last_error = RuntimeError(
                        f"Remotion CLI falhou (exit={return_code}):\n{tail_text}"
                    )
                    is_transient_err = (
                        "Timed out" in tail_text
                        or "connect to the browser" in tail_text
                        or "Failed to launch the browser" in tail_text
                        or "ECONNREFUSED" in tail_text
                    )
                    if is_transient_err and attempt_idx < len(gl_attempts):
                        logger.warning(
                            "Erro transitório no Remotion na tentativa %d; tentando novamente com --gl=swangle...",
                            attempt_idx,
                        )
                        continue
                    raise last_error

                assert last_error is not None
                raise last_error
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)
