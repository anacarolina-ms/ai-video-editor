"""Backend local FastAPI para o Web Studio em Tempo Real (v2).

Compartilha o mesmo SQLite (`temp/state.db`) com `bot.py`, serve mídia local via HTTP Range (206)
com whitelist estrita, protege acesso na LAN via `STUDIO_ACCESS_TOKEN` e reutiliza `build_remotion_props`
para manter fidelidade 100% entre o `@remotion/player` no navegador e o render 4K final.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import mimetypes
import re
from pathlib import Path
from typing import Any, Literal

from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from config import Settings, load_settings, setup_logging
from ai_director import AIDirector
from assets_manager import AssetsManager
from core.audio_cut_refiner import is_hesitation_word, refine_edit_plan_cuts
from core.stage_workflow import (
    EditStage,
    generate_proxy_540p_async,
    get_stage_spec,
    list_stage_specs,
)
from core.state_store import StateStore
from exporters import ExportRequest, ExportTarget, create_exporter, list_exporters
from drive_client import GoogleDriveClient
from models import CutSegment, EditPlan, ProjectState
from renderers import RenderRequest, create_renderer
from renderers.remotion_renderer import build_remotion_props
from subtitle_builder import snap_impact_cues_to_words

logger = logging.getLogger(__name__)

_RANGE_RE = re.compile(r"bytes=(\d*)-(\d*)")
mimetypes.add_type("font/ttf", ".ttf")
mimetypes.add_type("font/otf", ".otf")
mimetypes.add_type("font/woff2", ".woff2")
mimetypes.add_type("video/mp4", ".mp4")
mimetypes.add_type("video/quicktime", ".mov")


class _MediaRegistry:
    """Adapter compatível com `EphemeralMediaServer.register()` para servir mídia via FastAPI."""

    def __init__(self, access_token: str = "") -> None:
        self._files: dict[str, Path] = {}
        self._path_to_key: dict[Path, str] = {}
        self._access_token = access_token

    def register(self, path: Path) -> str:
        resolved = path.resolve()
        key = self._path_to_key.get(resolved)
        if key is None:
            digest = hashlib.sha256(str(resolved).encode("utf-8")).hexdigest()[:14]
            suffix = resolved.suffix.lower() or ".bin"
            key = f"{digest}{suffix}"
            self._files[key] = resolved
            self._path_to_key[resolved] = key
        url = f"/api/media/{key}"
        if self._access_token:
            url = f"{url}?token={self._access_token}"
        return url

    def resolve(self, key: str) -> Path | None:
        return self._files.get(key)


class SavePlanPayload(BaseModel):
    plan: EditPlan
    instruction: str = Field(default="Ajuste manual no Web Studio", max_length=300)
    stage: str = Field(default="manual", max_length=40)


class RunStagePayload(BaseModel):
    instruction: str = Field(default="", max_length=1200)


class ExportPayload(BaseModel):
    target: ExportTarget = "clean_bundle"
    project_name: str = Field(default="", max_length=80)
    include_voice_polish: bool = True


class RenderPayload(BaseModel):
    quality: Literal["preview_720p", "final_4k"] = "preview_720p"


class SendTelegramPayload(BaseModel):
    force_render: bool = True


def _stream_file_range(file_path: Path, request: Request) -> Response:
    """Serve um arquivo local com suporte completo a HTTP 206 Partial Content (Range)."""
    file_size = file_path.stat().st_size
    mime_type, _ = mimetypes.guess_type(str(file_path))
    content_type = mime_type or "application/octet-stream"

    range_header = request.headers.get("range")
    start = 0
    end = file_size - 1
    status_code = 200

    if range_header:
        match = _RANGE_RE.match(range_header.strip())
        if match:
            raw_start, raw_end = match.groups()
            if raw_start:
                start = int(raw_start)
            if raw_end:
                end = int(raw_end)
            elif not raw_start and raw_end:
                suffix = int(raw_end)
                start = max(0, file_size - suffix)
                end = file_size - 1

            if start >= file_size or start > end:
                return Response(
                    status_code=416,
                    headers={"Content-Range": f"bytes */{file_size}", "Accept-Ranges": "bytes"},
                )
            end = min(end, file_size - 1)
            status_code = 206

    content_length = max(0, end - start + 1)

    def _iter_chunks():
        with file_path.open("rb") as fh:
            fh.seek(start)
            remaining = content_length
            while remaining > 0:
                chunk = fh.read(min(256 * 1024, remaining))
                if not chunk:
                    break
                yield chunk
                remaining -= len(chunk)

    headers = {
        "Accept-Ranges": "bytes",
        "Content-Length": str(content_length),
        "Cache-Control": "no-cache",
    }
    if status_code == 206:
        headers["Content-Range"] = f"bytes {start}-{end}/{file_size}"

    return StreamingResponse(
        _iter_chunks(),
        status_code=status_code,
        media_type=content_type,
        headers=headers,
    )


def _default_plan_for_project(project: ProjectState) -> EditPlan:
    if project.current_plan is not None:
        return project.current_plan
    return EditPlan(
        summary_pt="Plano inicial (vídeo completo sem cortes)",
        segments=[CutSegment(start=0.0, end=max(0.2, project.metadata.duration), reason="Vídeo completo")],
    )


def create_studio_app(
    settings: Settings | None = None,
    *,
    state_store: StateStore | None = None,
    assets_manager: AssetsManager | None = None,
    ai_director: AIDirector | None = None,
) -> FastAPI:
    """Factory do aplicativo FastAPI do Web Studio (injetável para testes e CLI)."""
    cfg = settings or load_settings(require_secrets=False)
    cfg.ensure_directories()
    store = state_store or StateStore(cfg.temp_dir / "state.db")
    assets = assets_manager or AssetsManager(cfg)
    director = ai_director
    media_registry = _MediaRegistry(access_token=cfg.studio_access_token)
    render_lock = asyncio.Lock()

    app = FastAPI(title="AI Video Editor — Web Studio API", version="2.0.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=(
            r"^https?://(localhost|127\.0\.0\.1|"
            r"192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+|"
            r"172\.(1[6-9]|2\d|3[0-1])\.\d+\.\d+)(:\d+)?$"
        ),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-Studio-Token", "Range"],
    )

    if cfg.studio_host in {"0.0.0.0", "::"} and not cfg.studio_access_token:
        logger.warning(
            "Web Studio exposto em %s:%s sem STUDIO_ACCESS_TOKEN configurado. "
            "Defina STUDIO_ACCESS_TOKEN no .env para proteger o acesso na rede local.",
            cfg.studio_host,
            cfg.studio_port,
        )

    def _require_token(
        x_studio_token: str | None = Header(default=None),
        token: str | None = Query(default=None),
    ) -> None:
        expected = cfg.studio_access_token
        if not expected:
            return
        supplied = (x_studio_token or token or "").strip()
        if not supplied or not hmac.compare_digest(supplied, expected):
            raise HTTPException(status_code=401, detail="Token de acesso do Studio inválido ou ausente.")

    def _build_project_remotion_props(project: ProjectState, plan: EditPlan) -> dict[str, Any]:
        video_path = Path(project.raw_video_path)
        if project.proxy_video_path and Path(project.proxy_video_path).is_file():
            video_path = Path(project.proxy_video_path)

        if not video_path.is_file():
            return {}

        req = RenderRequest(
            project_id=project.project_id,
            input_video=video_path,
            output_video=cfg.temp_previews_dir / f"{project.project_id}_studio.mp4",
            plan=plan,
            metadata=project.metadata,
            words=project.transcript.all_words(),
            quality="preview_720p",
            watermark_text=cfg.watermark_text,
            use_nvenc=cfg.use_nvenc,
        )
        return build_remotion_props(
            request=req,
            server=media_registry,  # type: ignore[arg-type]
            settings=cfg,
            assets_manager=assets,
            polished_audio_path=None,
        )

    def _serialize_project_detail(project: ProjectState) -> dict[str, Any]:
        plan = _default_plan_for_project(project)
        all_words = project.transcript.all_words()
        hesitation_indices = [
            idx
            for idx, w in enumerate(all_words)
            if is_hesitation_word(
                w,
                all_words[idx - 1] if idx > 0 else None,
                all_words[idx + 1] if idx + 1 < len(all_words) else None,
            )
        ]
        proxy_ready = bool(project.proxy_video_path and Path(project.proxy_video_path).is_file())
        return {
            "project_id": project.project_id,
            "user_id": project.user_id,
            "raw_video_path": project.raw_video_path,
            "proxy_video_path": project.proxy_video_path,
            "proxy_ready": proxy_ready,
            "metadata": project.metadata.model_dump(),
            "transcript": project.transcript.model_dump(),
            "words": [w.model_dump() for w in all_words],
            "hesitation_indices": hesitation_indices,
            "plan": plan.model_dump(),
            "has_saved_plan": project.current_plan is not None,
            "versions": store.list_plan_versions(project.project_id),
            "checkpoint": store.get_project_checkpoint(project.project_id),
            "remotion_props": _build_project_remotion_props(project, plan),
        }

    def _get_or_404(project_id: str) -> ProjectState:
        project = store.get_project_by_id(project_id)
        if project is None:
            raise HTTPException(status_code=404, detail=f"Projeto '{project_id}' não encontrado.")
        return project

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "app": "ai-video-editor-studio", "version": "2.0"}

    @app.get("/api/schema/edit-plan", dependencies=[Depends(_require_token)])
    def edit_plan_schema() -> dict[str, Any]:
        """Retorna o JSON Schema completo e vivo do contrato `EditPlan` (Pydantic)."""
        return EditPlan.model_json_schema()

    @app.get("/api/meta", dependencies=[Depends(_require_token)])
    def meta() -> dict[str, Any]:
        return {
            "stages": list_stage_specs(),
            "exporters": list_exporters(),
            "studio_url": cfg.studio_public_url(),
            "auth_required": bool(cfg.studio_access_token),
        }

    @app.get("/api/assets", dependencies=[Depends(_require_token)])
    def list_assets(category: str | None = Query(default=None)) -> dict[str, Any]:
        """Lista os insumos indexados em `assets/catalog.json` (BGM, SFX, overlays, imagens)."""
        items = assets.items or assets.load_catalog()
        filtered = [
            {
                "asset_id": item.asset_id,
                "name": item.name,
                "category": item.category,
                "folder_name": item.folder_name,
                "duration": item.duration,
            }
            for item in items
            if category is None or item.category == category
        ]
        return {"assets": filtered}

    @app.get("/api/assets/{asset_id}/file", dependencies=[Depends(_require_token)])
    def stream_asset_file(asset_id: str, request: Request) -> Response:
        """Serve o arquivo de mídia de um asset do catálogo (para preview de SFX/BGM e miniaturas)."""
        asset_path = assets.resolve_asset_path(asset_id)
        if asset_path is None or not asset_path.is_file():
            raise HTTPException(status_code=404, detail=f"Asset '{asset_id}' não encontrado no disco.")
        return _stream_file_range(asset_path, request)

    _ALLOWED_UPLOAD_EXTS = {
        ".png", ".jpg", ".jpeg", ".webp", ".gif",
        ".mp4", ".mov", ".webm",
        ".wav", ".mp3", ".m4a", ".ogg",
    }
    _MAX_UPLOAD_BYTES = 50 * 1024 * 1024  # 50 MB

    def _validate_upload_magic_bytes(data: bytes, ext: str) -> bool:
        """Valida a assinatura binária (magic bytes) para evitar arquivos disfarçados."""
        head = data[:16]
        if ext == ".png":
            return head.startswith(b"\x89PNG\r\n\x1a\n")
        if ext in {".jpg", ".jpeg"}:
            return head.startswith(b"\xff\xd8\xff")
        if ext == ".gif":
            return head.startswith((b"GIF87a", b"GIF89a"))
        if ext == ".webp":
            return head[:4] == b"RIFF" and head[8:12] == b"WEBP"
        if ext == ".wav":
            return head[:4] == b"RIFF" and head[8:12] == b"WAVE"
        if ext == ".ogg":
            return head.startswith(b"OggS")
        if ext == ".webm":
            return head.startswith(b"\x1a\x45\xdf\xa3")
        if ext in {".mp4", ".mov", ".m4a"}:
            return b"ftyp" in head or b"moov" in head or b"mdat" in head
        if ext == ".mp3":
            return head.startswith(b"ID3") or (len(head) >= 2 and head[0] == 0xFF and (head[1] & 0xE0) == 0xE0)
        return False

    def _backup_asset_to_drive(asset_id: str, file_path: Path) -> None:
        try:
            client = GoogleDriveClient(cfg)
            file_id, _ = client.upload_studio_asset(file_path, folder_name="Studio_Uploads")
            assets.update_asset_drive_id(asset_id, file_id)
        except Exception as exc:
            logger.warning("Backup no Google Drive para '%s' falhou (mantido localmente): %s", file_path.name, exc)

    @app.post("/api/assets/upload", dependencies=[Depends(_require_token)])
    async def upload_custom_asset(
        background_tasks: BackgroundTasks,
        file: UploadFile = File(...),
        category: str | None = Form(default=None),
        backup_to_drive: bool = Form(default=True),
    ) -> dict[str, Any]:
        """Recebe imagem/GIF/vídeo/SFX/BGM via Drag & Drop, registra no catálogo e faz backup opcional no Drive."""
        orig_name = Path(file.filename or "upload.bin").name
        ext = Path(orig_name).suffix.lower()
        if ext not in _ALLOWED_UPLOAD_EXTS:
            raise HTTPException(
                status_code=400,
                detail=f"Formato '{ext or 'desconhecido'}' não suportado. Use PNG, JPG, WEBP, GIF, MP4, MOV, WAV ou MP3.",
            )

        raw_bytes = await file.read()
        if not raw_bytes:
            raise HTTPException(status_code=400, detail="Arquivo enviado está vazio.")
        if len(raw_bytes) > _MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Arquivo excede o limite de 50 MB.")
        if not _validate_upload_magic_bytes(raw_bytes, ext):
            raise HTTPException(
                status_code=400,
                detail=f"O conteúdo do arquivo não corresponde ao formato '{ext}'.",
            )

        safe_stem = re.sub(r"[^a-zA-Z0-9À-ÿ_-]+", "_", Path(orig_name).stem).strip("_") or "asset"
        short_hash = hashlib.sha1(raw_bytes).hexdigest()[:6]
        uploads_dir = cfg.assets_dir / "uploads"
        uploads_dir.mkdir(parents=True, exist_ok=True)
        dest_path = uploads_dir / f"{safe_stem}_{short_hash}{ext}"
        dest_path.write_bytes(raw_bytes)

        valid_cat = category if category in {"sfx", "bgm", "overlay", "image", "font"} else None
        item = assets.register_local_asset(
            dest_path,
            category=valid_cat,  # type: ignore[arg-type]
            folder_name="Studio_Uploads",
        )

        drive_backup_queued = False
        if backup_to_drive and cfg.google_drive_token_file.is_file():
            background_tasks.add_task(_backup_asset_to_drive, item.asset_id, dest_path)
            drive_backup_queued = True

        return {
            "asset": item.model_dump(),
            "drive_backup_queued": drive_backup_queued,
        }

    @app.get("/api/projects", dependencies=[Depends(_require_token)])
    def list_projects(
        limit: int = Query(default=20, ge=1, le=100),
        include_archived: bool = Query(default=False),
    ) -> dict[str, Any]:
        rows = store.list_recent_projects(limit=limit, include_cancelled=include_archived)
        filtered: list[dict[str, object]] = []
        for row in rows:
            raw_ok = bool(row.get("raw_video_path") and Path(str(row["raw_video_path"])).is_file())
            proxy_ok = bool(row.get("proxy_video_path") and Path(str(row["proxy_video_path"])).is_file())
            media_available = raw_ok or proxy_ok
            row["media_available"] = media_available
            if include_archived or media_available:
                filtered.append(row)
        return {"projects": filtered}

    @app.get("/api/projects/{project_id}", dependencies=[Depends(_require_token)])
    def get_project(project_id: str) -> dict[str, Any]:
        project = _get_or_404(project_id)
        return _serialize_project_detail(project)

    @app.post("/api/projects/{project_id}/proxy", dependencies=[Depends(_require_token)])
    async def build_proxy(project_id: str) -> dict[str, Any]:
        project = _get_or_404(project_id)
        raw_path = Path(project.raw_video_path)
        if not raw_path.is_file():
            raise HTTPException(status_code=404, detail="Vídeo bruto não encontrado em disco.")
        proxy_out = cfg.temp_proxies_dir / f"{project.project_id}_proxy_540p.mp4"
        await generate_proxy_540p_async(raw_path, proxy_out)
        store.update_proxy_path(project.project_id, str(proxy_out))
        updated = _get_or_404(project_id)
        return {
            "proxy_video_path": str(proxy_out),
            "remotion_props": _build_project_remotion_props(updated, _default_plan_for_project(updated)),
        }

    @app.put("/api/projects/{project_id}/plan", dependencies=[Depends(_require_token)])
    def save_plan(project_id: str, payload: SavePlanPayload) -> dict[str, Any]:
        project = _get_or_404(project_id)
        # Aceita tanto o hash asset_id (ex: bgm_1a2b3c4d) quanto o nome do arquivo (ex: switch, whoosh)
        resolved_audio = [
            cue.model_copy(update={"asset_id": assets.resolve_asset_id(cue.asset_id) or cue.asset_id})
            for cue in payload.plan.audio_cues
        ]
        resolved_visual = [
            cue.model_copy(update={"asset_id": assets.resolve_asset_id(cue.asset_id) or cue.asset_id})
            for cue in payload.plan.visual_cues
        ]
        resolved_grids = [
            grid.model_copy(
                update={
                    "asset_ids": [assets.resolve_asset_id(aid) or aid for aid in grid.asset_ids]
                }
            )
            for grid in payload.plan.media_grids
        ]
        normalized_plan = payload.plan.model_copy(
            update={
                "audio_cues": resolved_audio,
                "visual_cues": resolved_visual,
                "media_grids": resolved_grids,
            }
        )
        sanitized = normalized_plan.sanitized(
            video_duration=project.metadata.duration,
            valid_asset_ids=assets.valid_asset_ids() or None,
        )
        version = store.save_plan_version(
            project.project_id,
            payload.instruction,
            sanitized,
            stage=payload.stage,
        )
        updated = _get_or_404(project_id)
        return {
            "version": version,
            "plan": sanitized.model_dump(),
            "versions": store.list_plan_versions(project.project_id),
            "remotion_props": _build_project_remotion_props(updated, sanitized),
        }

    @app.post("/api/projects/{project_id}/undo", dependencies=[Depends(_require_token)])
    def undo_plan(project_id: str) -> dict[str, Any]:
        _get_or_404(project_id)
        restored = store.undo_last_plan_version(project_id)
        if restored is None:
            raise HTTPException(status_code=409, detail="Não há versão anterior para desfazer.")
        prev_version, prev_plan = restored
        updated = _get_or_404(project_id)
        return {
            "version": prev_version,
            "plan": prev_plan.model_dump(),
            "versions": store.list_plan_versions(project_id),
            "remotion_props": _build_project_remotion_props(updated, prev_plan),
        }

    @app.post("/api/projects/{project_id}/stage/{stage}", dependencies=[Depends(_require_token)])
    async def run_stage(project_id: str, stage: EditStage, payload: RunStagePayload) -> dict[str, Any]:
        project = _get_or_404(project_id)
        spec = get_stage_spec(stage)
        instruction = payload.instruction.strip() or spec.default_instruction

        active_director = director
        if active_director is None:
            if not cfg.gemini_api_key:
                raise HTTPException(status_code=503, detail="GEMINI_API_KEY não configurada no .env.")
            active_director = AIDirector(cfg, assets)

        try:
            plan = await active_director.create_edit_plan_async(
                transcript=project.transcript,
                metadata=project.metadata,
                user_instruction=instruction,
                previous_plan=project.current_plan,
                instruction_history=project.instruction_history,
                stage=stage,
            )
        except Exception as exc:
            logger.warning("Falha ao executar etapa '%s' no Gemini: %s", stage, exc)
            raise HTTPException(
                status_code=503,
                detail=f"Gemini temporariamente indisponível/lento nesta etapa ({type(exc).__name__}). Tente novamente em alguns segundos.",
            ) from exc
        all_words = project.transcript.all_words()
        if stage in {"full", "rough_cut"} and Path(project.raw_video_path).is_file():
            plan = await asyncio.to_thread(
                refine_edit_plan_cuts,
                plan,
                Path(project.raw_video_path),
                all_words,
                project.metadata.duration,
            )
        plan = snap_impact_cues_to_words(plan, all_words)
        version = store.save_plan_version(
            project.project_id,
            f"[{stage}] {instruction}",
            plan,
            stage=stage,
        )
        updated = _get_or_404(project_id)
        return {
            "stage": stage,
            "version": version,
            "plan": plan.model_dump(),
            "versions": store.list_plan_versions(project.project_id),
            "remotion_props": _build_project_remotion_props(updated, plan),
        }

    @app.post("/api/projects/{project_id}/export", dependencies=[Depends(_require_token)])
    async def export_project(project_id: str, payload: ExportPayload) -> dict[str, Any]:
        project = _get_or_404(project_id)
        plan = _default_plan_for_project(project)
        raw_path = Path(project.raw_video_path)
        if not raw_path.is_file():
            raise HTTPException(status_code=404, detail="Vídeo bruto não encontrado em disco.")

        exporter = create_exporter(payload.target, cfg, assets)
        req = ExportRequest(
            project_id=project.project_id,
            raw_video_path=raw_path,
            metadata=project.metadata,
            transcript=project.transcript,
            plan=plan,
            output_dir=cfg.temp_exports_dir,
            project_name=payload.project_name.strip(),
            include_voice_polish=payload.include_voice_polish,
        )
        res = await exporter.export(req)
        return {
            "target": res.target,
            "output_dir": str(res.output_dir),
            "primary_path": str(res.primary_path),
            "artifacts": res.artifacts,
            "instructions_pt": res.instructions_pt,
            "warnings": res.warnings,
        }

    @app.post("/api/projects/{project_id}/render", dependencies=[Depends(_require_token)])
    async def render_project(project_id: str, payload: RenderPayload) -> dict[str, Any]:
        project = _get_or_404(project_id)
        plan = _default_plan_for_project(project)
        raw_path = Path(project.raw_video_path)
        if not raw_path.is_file():
            raise HTTPException(status_code=404, detail="Vídeo bruto não encontrado em disco.")

        if render_lock.locked():
            raise HTTPException(status_code=409, detail="Já existe um render pesado em andamento na máquina.")

        async with render_lock:
            renderer = create_renderer(cfg, assets)
            out_dir = cfg.temp_final_dir if payload.quality == "final_4k" else cfg.temp_previews_dir
            suffix = "final_4k" if payload.quality == "final_4k" else "preview_720p"
            out_path = out_dir / f"{project.project_id}_{suffix}.mp4"
            job_id = store.enqueue_render_job(project.project_id, quality=payload.quality, engine=renderer.name)
            store.update_render_job(job_id, status="RUNNING")
            try:
                result = await renderer.render(
                    RenderRequest(
                        project_id=project.project_id,
                        input_video=raw_path,
                        output_video=out_path,
                        plan=plan,
                        metadata=project.metadata,
                        words=project.transcript.all_words(),
                        quality=payload.quality,
                        watermark_text=cfg.watermark_text,
                        use_nvenc=cfg.use_nvenc,
                    )
                )
            except Exception as exc:
                store.update_render_job(job_id, status="FAILED", error_message=str(exc))
                raise HTTPException(status_code=500, detail=f"Erro ao renderizar: {exc}") from exc

            store.update_render_job(
                job_id,
                status="COMPLETED",
                engine=result.engine_used,
                output_path=str(result.output_path),
            )
            if payload.quality == "final_4k":
                store.update_checkpoint(project.project_id, stage="RENDERED_4K", final_4k_path=str(result.output_path))
            else:
                store.update_checkpoint(
                    project.project_id, stage="PREVIEW_READY", latest_preview_path=str(result.output_path)
                )
            return {
                "job_id": job_id,
                "engine_used": result.engine_used,
                "output_path": str(result.output_path),
                "used_fallback": result.used_fallback,
            }

    @app.post("/api/projects/{project_id}/send-telegram", dependencies=[Depends(_require_token)])
    async def send_preview_to_telegram(
        project_id: str,
        payload: SendTelegramPayload = SendTelegramPayload(),
    ) -> dict[str, Any]:
        """Renderiza (720p) o plano atual e envia a prévia diretamente para o Telegram autorizado."""
        if not cfg.telegram_bot_token or not cfg.allowed_user_id:
            raise HTTPException(
                status_code=503,
                detail="TELEGRAM_BOT_TOKEN ou ALLOWED_USER_ID não configurados no .env.",
            )

        project = _get_or_404(project_id)
        plan = _default_plan_for_project(project)
        raw_path = Path(project.raw_video_path)
        if not raw_path.is_file():
            raise HTTPException(status_code=404, detail="Vídeo bruto não encontrado em disco.")

        preview_path = (
            Path(project.latest_preview_path)
            if (not payload.force_render and project.latest_preview_path and Path(project.latest_preview_path).is_file())
            else None
        )

        if preview_path is None:
            if render_lock.locked():
                raise HTTPException(status_code=409, detail="Já existe um render pesado em andamento na máquina.")
            async with render_lock:
                renderer = create_renderer(cfg, assets)
                ver_num = max(1, len(store.list_plan_versions(project.project_id)))
                out_path = cfg.temp_previews_dir / f"{project.project_id}_studio_v{ver_num}.mp4"
                job_id = store.enqueue_render_job(project.project_id, quality="preview_720p", engine=renderer.name)
                store.update_render_job(job_id, status="RUNNING")
                try:
                    result = await renderer.render(
                        RenderRequest(
                            project_id=project.project_id,
                            input_video=raw_path,
                            output_video=out_path,
                            plan=plan,
                            metadata=project.metadata,
                            words=project.transcript.all_words(),
                            quality="preview_720p",
                            watermark_text=cfg.watermark_text,
                            use_nvenc=cfg.use_nvenc,
                        )
                    )
                except Exception as exc:
                    store.update_render_job(job_id, status="FAILED", error_message=str(exc))
                    raise HTTPException(status_code=500, detail=f"Erro ao renderizar prévia 720p: {exc}") from exc
                store.update_render_job(
                    job_id,
                    status="COMPLETED",
                    engine=result.engine_used,
                    output_path=str(result.output_path),
                )
                store.update_checkpoint(
                    project.project_id,
                    stage="PREVIEW_READY",
                    latest_preview_path=str(result.output_path),
                )
                preview_path = result.output_path

        size_bytes = preview_path.stat().st_size
        size_mb = round(size_bytes / (1024 * 1024), 2)
        ver_count = len(store.list_plan_versions(project.project_id))
        caption = (
            f"🎬 Prévia 720p (Web Studio • {project.project_id} • v{ver_count})\n"
            f"{plan.summary_pt[:800]}"
        )

        from telegram import Bot

        bot = Bot(token=cfg.telegram_bot_token)
        try:
            async with bot:
                with preview_path.open("rb") as video_fh:
                    await bot.send_video(
                        chat_id=cfg.allowed_user_id,
                        video=video_fh,
                        caption=caption,
                        supports_streaming=True,
                        read_timeout=120,
                        write_timeout=180,
                    )
        except Exception as exc:
            logger.exception("Falha ao enviar prévia para o Telegram")
            raise HTTPException(
                status_code=502,
                detail=f"Prévia renderizada ({preview_path}), mas falhou envio ao Telegram: {exc}",
            ) from exc

        return {
            "sent": True,
            "chat_id": cfg.allowed_user_id,
            "preview_path": str(preview_path),
            "size_mb": size_mb,
        }

    @app.get("/api/media/{key}", dependencies=[Depends(_require_token)])
    def serve_media(key: str, request: Request) -> Response:
        file_path = media_registry.resolve(key)
        if file_path is None or not file_path.is_file():
            raise HTTPException(status_code=404, detail="Arquivo de mídia não registrado.")
        return _stream_file_range(file_path, request)

    # Serve o build estático do Web Studio (apps/studio/dist) se existir
    studio_dist = cfg.base_dir / "apps" / "studio" / "dist"
    if studio_dist.is_dir():
        assets_sub = studio_dist / "assets"
        if assets_sub.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_sub)), name="studio_assets")

        @app.get("/{full_path:path}")
        def serve_spa(full_path: str) -> Response:
            if full_path.startswith("api/"):
                return JSONResponse({"detail": "Not Found"}, status_code=404)
            candidate = studio_dist / full_path
            if full_path and candidate.is_file():
                return FileResponse(str(candidate))
            index_file = studio_dist / "index.html"
            if index_file.is_file():
                return FileResponse(str(index_file))
            return JSONResponse({"detail": "Studio frontend não compilado. Rode `npm run build` em studio/."}, status_code=404)

    return app


def main() -> None:
    import uvicorn

    settings = load_settings(require_secrets=False)
    setup_logging(settings.log_level)
    app = create_studio_app(settings)
    logger.info("Web Studio API rodando em http://127.0.0.1:%s", settings.studio_port)
    logger.info("Link acessível (PC/Tablet/Celular na LAN): %s", settings.studio_public_url())
    try:
        uvicorn.run(
            app,
            host=settings.studio_host,
            port=settings.studio_port,
            log_level="info",
            timeout_graceful_shutdown=2,
        )
    except KeyboardInterrupt:
        logger.info("Web Studio encerrado.")


if __name__ == "__main__":
    main()
