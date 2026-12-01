"""CapCutCloudExporter — prepara pacote `stdraft` compatível com o conector oficial CapCut Web/MCP.

Gera `captions.json`, `sfx.json` e `stdraft_payload.json` no formato esperado pelo fluxo oficial
`external_mcp` (`capcut_creation` / `capcut-x-codex`), suportado no Brasil.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from assets_manager import AssetsManager
from config import Settings
from exporters.base import BaseExporter, ExportRequest, ExportResult, build_caption_chunks, build_srt_content


def build_capcut_cloud_payload(
    request: ExportRequest,
    assets_manager: AssetsManager,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """Constrói `captions.json`, `sfx.json` e `stdraft_payload.json` para o conector oficial do CapCut."""
    plan = request.plan

    captions_payload: list[dict[str, Any]] = []
    for start_s, end_s, _text, words in build_caption_chunks(request.transcript, plan):
        line_tokens = [
            {
                "text": w.word.strip(),
                "kind": "big",
                "t": round(w.start, 3),
            }
            for w in words
            if w.word.strip()
        ]
        if line_tokens:
            captions_payload.append(
                {
                    "start": round(start_s, 3),
                    "end": round(end_s, 3),
                    "over_light": False,
                    "lines": [line_tokens],
                }
            )

    sfx_payload: list[dict[str, Any]] = []
    for cue in plan.audio_cues:
        asset = assets_manager.get_asset(cue.asset_id)
        name = asset.name if asset else cue.asset_id
        linear_vol = round(max(0.05, min(1.0, 10 ** (cue.volume_db / 20.0))), 3)
        sfx_payload.append(
            {
                "name": name,
                "kind": cue.kind,
                "t": round(cue.start, 3),
                "end": round(cue.end, 3) if cue.end is not None else None,
                "vol": linear_vol,
            }
        )

    stdraft_payload: dict[str, Any] = {
        "project_id": request.project_id,
        "project_name": request.project_name or f"AIEditor_{request.project_id}",
        "aspect_ratio": plan.framing.aspect_ratio,
        "edited_duration": plan.edited_duration,
        "mcp_endpoint": "https://www.capcut.com/api/external_mcp",
        "captions_count": len(captions_payload),
        "sfx_count": len(sfx_payload),
        "segments": [seg.model_dump() for seg in plan.segments],
        "captions": captions_payload,
        "sfx": sfx_payload,
    }
    return captions_payload, sfx_payload, stdraft_payload


class CapCutCloudExporter(BaseExporter):
    """Exporta pacote pronto para envio ao CapCut Web/Cloud via conector oficial (`external_mcp`)."""

    target = "capcut_cloud"
    label_pt = "CapCut Cloud / Web (Conector Oficial)"

    def __init__(self, settings: Settings, assets_manager: AssetsManager) -> None:
        self.settings = settings
        self.assets_manager = assets_manager

    async def export(self, request: ExportRequest) -> ExportResult:
        folder_name = request.project_name or f"{request.project_id}_capcut_cloud"
        out_dir = request.output_dir / folder_name
        out_dir.mkdir(parents=True, exist_ok=True)

        captions_payload, sfx_payload, stdraft_payload = build_capcut_cloud_payload(
            request,
            self.assets_manager,
        )

        captions_path = out_dir / "captions.json"
        sfx_path = out_dir / "sfx.json"
        stdraft_path = out_dir / "stdraft_payload.json"
        srt_path = out_dir / "subtitles.srt"

        captions_path.write_text(json.dumps(captions_payload, indent=2, ensure_ascii=False), encoding="utf-8")
        sfx_path.write_text(json.dumps(sfx_payload, indent=2, ensure_ascii=False), encoding="utf-8")
        stdraft_path.write_text(json.dumps(stdraft_payload, indent=2, ensure_ascii=False), encoding="utf-8")

        srt_content = build_srt_content(request.transcript, request.plan)
        if srt_content:
            srt_path.write_text(srt_content, encoding="utf-8")

        warnings: list[str] = []
        capcut_skills_dir = os.getenv("CAPCUT_SKILLS_DIR", "").strip()
        if not capcut_skills_dir or not Path(capcut_skills_dir).is_dir():
            warnings.append(
                "CAPCUT_SKILLS_DIR não configurado no .env. Pacote stdraft gerado localmente; "
                "para envio automático na nuvem, baixe o plugin oficial em "
                "https://www.capcut.com/tools/capcut-x-codex e autentique via external_mcp."
            )

        instructions = (
            f"Pacote CapCut Cloud gerado em `{out_dir}` (`stdraft_payload.json`, `captions.json`, `sfx.json`).\n"
            "Conecte sua conta CapCut ao endpoint oficial `https://www.capcut.com/api/external_mcp` "
            "(disponível no Brasil) para subir e abrir direto no CapCut Web/Mobile."
        )

        artifacts = {
            "stdraft_payload": str(stdraft_path),
            "captions_json": str(captions_path),
            "sfx_json": str(sfx_path),
        }
        if srt_content:
            artifacts["subtitles_srt"] = str(srt_path)

        return ExportResult(
            target="capcut_cloud",
            output_dir=out_dir,
            primary_path=stdraft_path,
            artifacts=artifacts,
            instructions_pt=instructions,
            warnings=warnings,
        )
