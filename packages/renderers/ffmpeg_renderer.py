"""Implementação de `BaseVideoRenderer` baseada em FFmpeg + legendas `.ass`."""

from __future__ import annotations

import uuid

from assets_manager import AssetsManager
from renderers.base import BaseVideoRenderer, ProgressCallback, RenderRequest, RenderResult
from subtitle_builder import build_ass_subtitles
from video_engine import compute_target_resolution, render_video_async


class FFmpegRenderer(BaseVideoRenderer):
    """Motor FFmpeg validado na v0 — atua como engine principal ou fallback automático."""

    name = "ffmpeg"

    def __init__(self, assets_manager: AssetsManager) -> None:
        self.assets_manager = assets_manager

    async def render(
        self,
        request: RenderRequest,
        *,
        progress_callback: ProgressCallback | None = None,
    ) -> RenderResult:
        target_w, target_h = compute_target_resolution(
            request.metadata,
            request.plan.framing.aspect_ratio,
            request.quality,
        )
        sub_path = request.output_video.parent / f"{request.project_id}_{uuid.uuid4().hex[:6]}.ass"
        built_sub = build_ass_subtitles(
            words=request.words,
            segments=request.plan.segments,
            config=request.plan.subtitles,
            play_res_x=target_w,
            play_res_y=target_h,
            output_path=sub_path,
            text_overlays=request.plan.text_overlays,
            subtitle_replacements=request.plan.subtitle_replacements,
            intro_card=request.plan.intro_card,
            watermark_text=request.watermark_text,
        )

        try:
            rendered = await render_video_async(
                input_video=request.input_video,
                output_video=request.output_video,
                meta=request.metadata,
                plan=request.plan,
                quality=request.quality,
                assets_manager=self.assets_manager,
                subtitle_path=built_sub,
                use_nvenc=request.use_nvenc if request.quality == "final_4k" else False,
                progress_callback=progress_callback,
            )
            return RenderResult(
                output_path=rendered,
                engine_used=self.name,
                width=target_w,
                height=target_h,
                used_fallback=False,
            )
        finally:
            if built_sub is not None:
                built_sub.unlink(missing_ok=True)
