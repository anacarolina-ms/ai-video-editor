"""Factory para seleção de exporters plugáveis (Strategy Pattern)."""

from __future__ import annotations

from assets_manager import AssetsManager
from config import Settings
from exporters.base import BaseExporter, ExportTarget
from exporters.capcut_cloud import CapCutCloudExporter
from exporters.capcut_local import CapCutLocalDraftExporter
from exporters.clean_bundle import CleanBundleExporter


def create_exporter(
    target: ExportTarget,
    settings: Settings,
    assets_manager: AssetsManager,
) -> BaseExporter:
    """Instancia o exporter correspondente ao `target` solicitado."""
    if target == "clean_bundle":
        return CleanBundleExporter(settings, assets_manager)
    if target == "capcut_local":
        return CapCutLocalDraftExporter(settings, assets_manager)
    if target == "capcut_cloud":
        return CapCutCloudExporter(settings, assets_manager)
    raise ValueError(f"Exporter desconhecido: {target}")


def list_exporters() -> list[dict[str, str]]:
    """Lista descritiva dos exporters disponíveis para UI, API e Telegram."""
    return [
        {
            "target": "clean_bundle",
            "label_pt": CleanBundleExporter.label_pt,
            "description_pt": "MP4 cortado sem efeitos queimados + .srt + stems de áudio (universal).",
        },
        {
            "target": "capcut_local",
            "label_pt": CapCutLocalDraftExporter.label_pt,
            "description_pt": "Pasta de rascunho local (draft_content.json) para CapCut Desktop Windows.",
        },
        {
            "target": "capcut_cloud",
            "label_pt": CapCutCloudExporter.label_pt,
            "description_pt": "Pacote stdraft (captions.json + sfx.json) para o conector oficial CapCut Web/MCP.",
        },
    ]
