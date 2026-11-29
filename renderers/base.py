"""Interface abstrata para motores de renderização de vídeo (Strategy Pattern)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from models import EditPlan, VideoMetadata, WordTimestamp

RenderQuality = Literal["preview_720p", "final_4k"]
ProgressCallback = Callable[[int], Awaitable[None]]


@dataclass(frozen=True)
class RenderRequest:
    """Contrato imutável entregue a qualquer motor de renderização."""

    project_id: str
    input_video: Path
    output_video: Path
    metadata: VideoMetadata
    plan: EditPlan
    words: list[WordTimestamp]
    quality: RenderQuality
    watermark_text: str = ""
    use_nvenc: bool = False


@dataclass(frozen=True)
class RenderResult:
    """Resultado determinístico retornado pelo motor de renderização."""

    output_path: Path
    engine_used: str
    width: int
    height: int
    used_fallback: bool = False


class BaseVideoRenderer(ABC):
    """Interface comum implementada por FFmpegRenderer e RemotionRenderer."""

    name: str = "base"

    @abstractmethod
    async def render(
        self,
        request: RenderRequest,
        *,
        progress_callback: ProgressCallback | None = None,
    ) -> RenderResult:
        """Renderiza o vídeo conforme `request` e devolve `RenderResult`."""
