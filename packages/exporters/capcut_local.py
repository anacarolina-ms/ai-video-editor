"""CapCutLocalDraftExporter — gera rascunho local (draft_content.json + draft_meta_info.json) para CapCut Desktop.

Opera em modo write-only: cria uma pasta de projeto nova com cortes reais na timeline (em microssegundos),
faixas de áudio/SFX e legendas nativas editáveis no CapCut Desktop Windows.
"""

from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path
from typing import Any

from assets_manager import AssetsManager
from config import Settings
from exporters.base import BaseExporter, ExportRequest, ExportResult, build_caption_chunks
from video_engine import compute_target_resolution

_US_PER_SEC = 1_000_000


def _sec_to_us(seconds: float) -> int:
    return max(0, int(round(seconds * _US_PER_SEC)))


def _new_id() -> str:
    return uuid.uuid4().hex.upper()


def detect_windows_capcut_drafts_dir(configured_dir: Path | None = None) -> Path | None:
    """Detecta a pasta padrão de rascunhos do CapCut Desktop no Windows."""
    if configured_dir is not None and configured_dir.is_dir():
        return configured_dir

    env_override = os.getenv("CAPCUT_DRAFTS_DIR", "").strip()
    if env_override:
        candidate = Path(env_override)
        if candidate.is_dir():
            return candidate

    local_app_data = os.getenv("LOCALAPPDATA", "").strip()
    if local_app_data:
        candidates = [
            Path(local_app_data) / "CapCut" / "User Data" / "Projects" / "com.lveditor.draft",
            Path(local_app_data) / "JianyingPro" / "User Data" / "Projects" / "com.lveditor.draft",
        ]
        for candidate in candidates:
            if candidate.is_dir():
                return candidate
    return None


def build_capcut_draft_payloads(
    request: ExportRequest,
    assets_manager: AssetsManager,
    draft_name: str,
) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    """Constrói `draft_content.json` e `draft_meta_info.json` compatíveis com CapCut Desktop."""
    warnings: list[str] = []
    plan = request.plan
    meta = request.metadata

    canvas_w, canvas_h = compute_target_resolution(meta, plan.framing, quality="720p")
    # Normaliza para 1080p padrão do CapCut (1080x1920 ou 1920x1080)
    if plan.framing.aspect_ratio == "9:16":
        canvas_w, canvas_h = 1080, 1920
    elif plan.framing.aspect_ratio == "16:9":
        canvas_w, canvas_h = 1920, 1080
    else:
        canvas_w, canvas_h = meta.width, meta.height

    fps = max(24.0, round(meta.fps, 2))
    raw_path_str = str(request.raw_video_path.resolve())
    total_duration_us = _sec_to_us(plan.edited_duration)
    raw_duration_us = _sec_to_us(meta.duration)

    # 1. Materiais e trilha de vídeo (cortes reais não-destrutivos)
    video_material_id = _new_id()
    video_materials: list[dict[str, Any]] = [
        {
            "id": video_material_id,
            "type": "video",
            "path": raw_path_str,
            "material_name": request.raw_video_path.name,
            "duration": raw_duration_us,
            "width": meta.width,
            "height": meta.height,
            "has_audio": meta.has_audio,
            "category_name": "local",
        }
    ]

    video_segments: list[dict[str, Any]] = []
    timeline_cursor_us = 0
    for seg in plan.segments:
        src_start_us = _sec_to_us(seg.start)
        seg_dur_us = _sec_to_us(max(0.05, seg.end - seg.start))
        scale = round(seg.zoom * plan.framing.zoom, 3)
        video_segments.append(
            {
                "id": _new_id(),
                "material_id": video_material_id,
                "source_timerange": {"start": src_start_us, "duration": seg_dur_us},
                "target_timerange": {"start": timeline_cursor_us, "duration": seg_dur_us},
                "clip": {
                    "alpha": 1.0,
                    "flip": {"horizontal": False, "vertical": False},
                    "rotation": 0.0,
                    "scale": {"x": scale, "y": scale},
                    "transform": {"x": 0.0, "y": 0.0},
                },
                "speed": 1.0,
                "volume": 1.0,
                "visible": True,
                "enable_adjust": True,
            }
        )
        timeline_cursor_us += seg_dur_us

    tracks: list[dict[str, Any]] = [
        {
            "id": _new_id(),
            "type": "video",
            "flag": 0,
            "attribute": 0,
            "segments": video_segments,
        }
    ]

    # 2. Materiais e trilha de áudio (SFX / BGM)
    audio_materials: list[dict[str, Any]] = []
    audio_segments: list[dict[str, Any]] = []
    for cue in plan.audio_cues:
        asset = assets_manager.get_asset(cue.asset_id)
        if asset is None or not Path(asset.local_path).is_file():
            warnings.append(f"Áudio '{cue.asset_id}' ignorado no draft CapCut (arquivo não encontrado).")
            continue
        audio_mat_id = _new_id()
        cue_dur_s = (
            max(0.1, cue.end - cue.start)
            if cue.end is not None
            else (asset.duration or 2.0)
        )
        cue_dur_us = _sec_to_us(cue_dur_s)
        # Converte dB para ganho linear [0.05 .. 2.0]
        linear_vol = round(max(0.05, min(2.0, 10 ** (cue.volume_db / 20.0))), 3)

        audio_materials.append(
            {
                "id": audio_mat_id,
                "type": "extract_music" if cue.kind == "bgm" else "sound",
                "path": str(Path(asset.local_path).resolve()),
                "name": asset.name,
                "duration": cue_dur_us,
                "category_name": "local",
            }
        )
        audio_segments.append(
            {
                "id": _new_id(),
                "material_id": audio_mat_id,
                "source_timerange": {"start": 0, "duration": cue_dur_us},
                "target_timerange": {"start": _sec_to_us(cue.start), "duration": cue_dur_us},
                "speed": 1.0,
                "volume": linear_vol,
                "visible": True,
            }
        )

    if audio_segments:
        tracks.append(
            {
                "id": _new_id(),
                "type": "audio",
                "flag": 0,
                "attribute": 0,
                "segments": audio_segments,
            }
        )

    # 3. Materiais e trilha de texto (legendas editáveis nativas)
    text_materials: list[dict[str, Any]] = []
    text_segments: list[dict[str, Any]] = []
    if plan.subtitles.enabled and plan.subtitles.style != "none":
        chunks = build_caption_chunks(request.transcript, plan)
        for start_s, end_s, caption_text, _ in chunks:
            text_mat_id = _new_id()
            dur_us = _sec_to_us(max(0.15, end_s - start_s))
            rich_content = json.dumps(
                {
                    "text": caption_text,
                    "styles": [
                        {
                            "fill": {"content": {"solid": {"color": [1.0, 1.0, 1.0]}}},
                            "size": round(8.0 * plan.subtitles.font_scale, 2),
                            "bold": True,
                            "range": [0, len(caption_text)],
                        }
                    ],
                },
                ensure_ascii=False,
            )
            text_materials.append(
                {
                    "id": text_mat_id,
                    "type": "subtitle",
                    "content": rich_content,
                    "font_size": round(8.0 * plan.subtitles.font_scale, 2),
                    "alignment": 1,
                    "text_color": "#FFFFFF",
                }
            )
            text_segments.append(
                {
                    "id": _new_id(),
                    "material_id": text_mat_id,
                    "target_timerange": {"start": _sec_to_us(start_s), "duration": dur_us},
                    "clip": {
                        "alpha": 1.0,
                        "flip": {"horizontal": False, "vertical": False},
                        "rotation": 0.0,
                        "scale": {"x": 1.0, "y": 1.0},
                        "transform": {"x": 0.0, "y": -0.58},
                    },
                    "visible": True,
                }
            )

    if text_segments:
        tracks.append(
            {
                "id": _new_id(),
                "type": "text",
                "flag": 0,
                "attribute": 0,
                "segments": text_segments,
            }
        )

    draft_id = _new_id()
    now_us = int(time.time() * _US_PER_SEC)

    draft_content: dict[str, Any] = {
        "id": draft_id,
        "name": draft_name,
        "version": 360000,
        "new_version": "110.0.0",
        "fps": fps,
        "duration": total_duration_us,
        "canvas_config": {
            "width": canvas_w,
            "height": canvas_h,
            "ratio": plan.framing.aspect_ratio if plan.framing.aspect_ratio != "original" else "original",
        },
        "materials": {
            "videos": video_materials,
            "audios": audio_materials,
            "texts": text_materials,
            "effects": [],
            "transitions": [],
            "speeds": [],
            "canvases": [],
            "sound_channel_mappings": [],
        },
        "tracks": tracks,
        "config": {
            "maintrack_adsorb": True,
            "subtitle_sync": True,
            "video_mute": False,
        },
        "create_time": now_us,
        "update_time": now_us,
    }

    draft_meta_info: dict[str, Any] = {
        "draft_id": draft_id,
        "draft_name": draft_name,
        "draft_fold_path": "",
        "draft_root_path": "",
        "tm_draft_create": now_us,
        "tm_draft_modified": now_us,
        "tm_duration": total_duration_us,
        "draft_materials": [],
        "draft_removable_storage_device": "",
    }

    if plan.text_overlays or plan.motion_cues or plan.retro_windows or plan.framed_card.enabled:
        warnings.append(
            "Motion graphics customizados do Remotion (janelas retrô, doodles, framed card) "
            "não existem nativamente no formato do CapCut; para levá-los, renderize via Remotion "
            "ou finalize os efeitos diretamente no CapCut."
        )

    return draft_content, draft_meta_info, warnings


class CapCutLocalDraftExporter(BaseExporter):
    """Exporta pasta de rascunho local (`draft_content.json` + `draft_meta_info.json`) para CapCut Desktop."""

    target = "capcut_local"
    label_pt = "CapCut Desktop (Rascunho Local)"

    def __init__(
        self,
        settings: Settings,
        assets_manager: AssetsManager,
        *,
        capcut_drafts_dir: Path | None = None,
    ) -> None:
        self.settings = settings
        self.assets_manager = assets_manager
        self._explicit_drafts_dir = capcut_drafts_dir

    async def export(self, request: ExportRequest) -> ExportResult:
        draft_name = request.project_name or f"AIEditor_{request.project_id}"
        detected_capcut_dir = detect_windows_capcut_drafts_dir(self._explicit_drafts_dir)

        target_root = detected_capcut_dir if detected_capcut_dir is not None else request.output_dir
        draft_dir = target_root / draft_name
        draft_dir.mkdir(parents=True, exist_ok=True)

        draft_content, draft_meta_info, warnings = build_capcut_draft_payloads(
            request,
            self.assets_manager,
            draft_name=draft_name,
        )
        draft_meta_info["draft_fold_path"] = str(draft_dir.resolve())
        draft_meta_info["draft_root_path"] = str(target_root.resolve())

        content_path = draft_dir / "draft_content.json"
        meta_path = draft_dir / "draft_meta_info.json"
        content_path.write_text(json.dumps(draft_content, indent=2, ensure_ascii=False), encoding="utf-8")
        meta_path.write_text(json.dumps(draft_meta_info, indent=2, ensure_ascii=False), encoding="utf-8")

        if detected_capcut_dir is not None:
            instructions = (
                f"Rascunho `{draft_name}` criado direto na pasta do CapCut Desktop (`{draft_dir}`).\n"
                "Abra (ou reinicie) o CapCut Desktop no Windows — o projeto aparecerá na sua lista de rascunhos "
                "com os cortes, áudios e legendas editáveis."
            )
        else:
            instructions = (
                f"Rascunho `{draft_name}` gerado em `{draft_dir}`.\n"
                "A pasta padrão do CapCut Desktop não foi detectada automaticamente; "
                "copie essa pasta para `%LOCALAPPDATA%\\CapCut\\User Data\\Projects\\com.lveditor.draft` "
                "ou configure `CAPCUT_DRAFTS_DIR` no `.env`."
            )

        return ExportResult(
            target="capcut_local",
            output_dir=draft_dir,
            primary_path=content_path,
            artifacts={
                "draft_content": str(content_path),
                "draft_meta_info": str(meta_path),
            },
            instructions_pt=instructions,
            warnings=warnings,
        )
