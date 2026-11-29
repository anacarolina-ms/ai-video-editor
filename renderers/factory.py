"""Factory para seleção do motor de renderização (Strategy Pattern)."""

from __future__ import annotations

import logging

from assets_manager import AssetsManager
from config import Settings
from renderers.base import BaseVideoRenderer
from renderers.ffmpeg_renderer import FFmpegRenderer
from renderers.remotion_renderer import RemotionRenderer

logger = logging.getLogger(__name__)


def create_renderer(
    settings: Settings,
    assets_manager: AssetsManager,
) -> BaseVideoRenderer:
    """Instancia o renderizador configurado em ``settings.render_engine``."""
    ffmpeg_renderer = FFmpegRenderer(settings, assets_manager)
    engine = (settings.render_engine or "remotion").strip().lower()

    if engine == "ffmpeg":
        logger.info("Motor de renderização selecionado: FFmpegRenderer")
        return ffmpeg_renderer

    remotion_renderer = RemotionRenderer(
        settings=settings,
        assets_manager=assets_manager,
        fallback_renderer=ffmpeg_renderer if settings.render_fallback_to_ffmpeg else None,
    )
    if not remotion_renderer.is_available():
        if settings.render_fallback_to_ffmpeg:
            logger.warning(
                "Remotion não está pronto (node_modules/npx ausente); usando FFmpegRenderer."
            )
            return ffmpeg_renderer
        logger.warning("Remotion selecionado, mas node_modules/npx não foram detectados.")
    else:
        logger.info(
            "Motor de renderização selecionado: RemotionRenderer (fallback_ffmpeg=%s)",
            settings.render_fallback_to_ffmpeg,
        )
    return remotion_renderer
