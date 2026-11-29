"""Camada de renderização de vídeo (Strategy Pattern: Remotion e FFmpeg)."""

from renderers.base import BaseVideoRenderer, RenderRequest, RenderResult
from renderers.factory import create_renderer
from renderers.ffmpeg_renderer import FFmpegRenderer
from renderers.media_server import EphemeralMediaServer
from renderers.remotion_renderer import RemotionRenderer

__all__ = [
    "BaseVideoRenderer",
    "EphemeralMediaServer",
    "FFmpegRenderer",
    "RemotionRenderer",
    "RenderRequest",
    "RenderResult",
    "create_renderer",
]
