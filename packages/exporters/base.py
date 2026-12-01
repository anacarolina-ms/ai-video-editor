"""Interface base (Strategy Pattern) para exportadores de projetos/etapas."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from models import EditPlan, Transcript, VideoMetadata, WordTimestamp
from subtitle_builder import (
    _group_words_into_chunks,
    apply_subtitle_replacements,
    remap_words_to_edited_timeline,
)

ExportTarget = Literal["clean_bundle", "capcut_local", "capcut_cloud"]


@dataclass(slots=True)
class ExportRequest:
    """Contrato imutável de entrada para qualquer exporter."""

    project_id: str
    raw_video_path: Path
    metadata: VideoMetadata
    transcript: Transcript
    plan: EditPlan
    output_dir: Path
    project_name: str = ""
    include_voice_polish: bool = True


@dataclass(slots=True)
class ExportResult:
    """Resultado padronizado de uma exportação."""

    target: ExportTarget
    output_dir: Path
    primary_path: Path
    artifacts: dict[str, str] = field(default_factory=dict)
    instructions_pt: str = ""
    warnings: list[str] = field(default_factory=list)


class BaseExporter(ABC):
    """Interface Strategy para exportar um EditPlan para editores externos."""

    target: ExportTarget
    label_pt: str

    @abstractmethod
    async def export(self, request: ExportRequest) -> ExportResult:
        """Executa a exportação e retorna os caminhos gerados."""


def format_srt_timestamp(seconds: float) -> str:
    """Converte segundos para formato SRT `HH:MM:SS,mmm`."""
    total_ms = max(0, int(round(seconds * 1000)))
    hours, rem = divmod(total_ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def build_caption_chunks(
    transcript: Transcript,
    plan: EditPlan,
) -> list[tuple[float, float, str, list[WordTimestamp]]]:
    """Remapeia palavras pós-corte, aplica correções ortográficas e agrupa em blocos de legenda."""
    raw_words = transcript.all_words()
    if not raw_words:
        return []

    remapped = remap_words_to_edited_timeline(raw_words, plan.segments)
    if plan.subtitle_replacements:
        remapped = apply_subtitle_replacements(remapped, plan.subtitle_replacements)

    max_words = max(1, min(plan.subtitles.max_words_per_line, 8))
    chunks = _group_words_into_chunks(remapped, max_words=max_words)
    result: list[tuple[float, float, str, list[WordTimestamp]]] = []
    for chunk in chunks:
        if not chunk:
            continue
        start = chunk[0].start
        end = max(chunk[-1].end, start + 0.15)
        text = " ".join(w.word.strip() for w in chunk if w.word.strip()).strip()
        if text:
            result.append((start, end, text, chunk))
    return result


def build_srt_content(transcript: Transcript, plan: EditPlan) -> str:
    """Gera o conteúdo `.srt` sincronizado com a timeline pós-corte do `EditPlan`."""
    chunks = build_caption_chunks(transcript, plan)
    lines: list[str] = []
    for idx, (start, end, text, _) in enumerate(chunks, start=1):
        lines.append(str(idx))
        lines.append(f"{format_srt_timestamp(start)} --> {format_srt_timestamp(end)}")
        lines.append(text)
        lines.append("")
    return "\n".join(lines).strip() + ("\n" if lines else "")
