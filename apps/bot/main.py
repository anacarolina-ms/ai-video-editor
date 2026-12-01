"""Bot Telegram assíncrono — Editor de Vídeo Automatizado por IA.

Fluxo de estados:
  WAITING_VIDEO -> WAITING_INSTRUCTIONS -> WAITING_APPROVAL (loop de ajustes) -> Render 4K + Upload Google Drive

Restrito estritamente ao usuário definido em `ALLOWED_USER_ID` no `.env`.
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
import uuid
import warnings
from collections.abc import Awaitable, Callable
from datetime import datetime
from functools import wraps
from pathlib import Path
from typing import Any

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.error import BadRequest, NetworkError, TimedOut
from telegram.warnings import PTBUserWarning
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

from config import (
    TELEGRAM_MAX_DOWNLOAD_BYTES,
    TELEGRAM_MAX_UPLOAD_BYTES,
    Settings,
    cleanup_paths,
    load_settings,
    setup_logging,
)
from ai_director import AIDirector
from assets_manager import AssetsManager
from check_env import ensure_ffmpeg_available
from core.audio_cut_refiner import refine_edit_plan_cuts
from core.stage_workflow import EditStage, get_stage_spec, list_stage_specs
from core.state_store import StateStore
from drive_client import GoogleDriveClient, is_google_drive_url
from exporters import ExportRequest, ExportTarget, create_exporter, list_exporters
from models import EditPlan, ProjectState, Transcript
from renderers import RenderRequest, create_renderer
from subtitle_builder import snap_impact_cues_to_words
from transcriber import Transcriber
from video_engine import FFmpegError, probe_video_async

logger = logging.getLogger(__name__)

# Estados da conversa
WAITING_VIDEO, WAITING_INSTRUCTIONS, WAITING_APPROVAL = range(3)

APPROVE_KEYWORDS = {"aprovar", "aprovado", "aprova", "pode renderizar", "renderizar 4k", "confirmar"}


class EditorBotApp:
    """Encapsula dependências e handlers do bot editor de vídeo."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.state_store = StateStore(settings.temp_dir / "state.db")
        self.drive_client = GoogleDriveClient(settings)
        self.assets_manager = AssetsManager(settings, drive_client=self.drive_client)
        self.renderer = create_renderer(settings, self.assets_manager)
        self.transcriber = Transcriber(settings)
        self.ai_director = AIDirector(settings, self.assets_manager)
        self._busy_users: set[int] = set()

    def _load_project(self, user_id: int) -> ProjectState | None:
        try:
            return self.state_store.get_active_project(user_id)
        except Exception as exc:
            logger.warning("Erro ao carregar projeto no SQLite para %s: %s", user_id, exc)
            return None

    def _cleanup_project(
        self,
        user_id: int,
        *,
        delete_final_file: Path | None = None,
        stage: str = "CANCELLED",
    ) -> None:
        project = self._load_project(user_id)
        paths_to_clean: list[Path | None] = [delete_final_file]
        if project:
            paths_to_clean.append(Path(project.raw_video_path))
            if project.latest_preview_path:
                paths_to_clean.append(Path(project.latest_preview_path))
            for sub_file in self.settings.temp_previews_dir.glob(f"{project.project_id}_*.ass"):
                paths_to_clean.append(sub_file)
            for sub_file in self.settings.temp_final_dir.glob(f"{project.project_id}_*.ass"):
                paths_to_clean.append(sub_file)
        if self.settings.auto_cleanup_temp:
            cleanup_paths(*paths_to_clean)
        self.state_store.close_active_project(user_id, stage=stage)  # type: ignore[arg-type]

    def _authorized_only(
        self,
        func: Callable[[Update, ContextTypes.DEFAULT_TYPE], Awaitable[Any]],
    ) -> Callable[[Update, ContextTypes.DEFAULT_TYPE], Awaitable[Any]]:
        @wraps(func)
        async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE) -> Any:
            user = update.effective_user
            if user is None or user.id != self.settings.allowed_user_id:
                logger.warning(
                    "Acesso ignorado de usuário não autorizado: %s",
                    user.id if user else "desconhecido",
                )
                return ConversationHandler.END
            return await func(update, context)

        return wrapper

    @staticmethod
    def _approval_keyboard(*, can_undo: bool = False) -> InlineKeyboardMarkup:
        rows: list[list[InlineKeyboardButton]] = [
            [
                InlineKeyboardButton("✅ Aprovar e Subir 4K pro Drive", callback_data="approve_4k"),
            ],
            [
                InlineKeyboardButton("📦 Exportar (CapCut / Limpo)", callback_data="open_export_menu"),
                InlineKeyboardButton("🎛️ Abrir Web Studio", callback_data="open_studio_link"),
            ],
        ]
        if can_undo:
            rows.append(
                [
                    InlineKeyboardButton("↩️ Desfazer Último Ajuste", callback_data="undo_plan"),
                ]
            )
        rows.append(
            [
                InlineKeyboardButton("🗑️ Cancelar Projeto", callback_data="cancel_project"),
            ]
        )
        return InlineKeyboardMarkup(rows)

    @staticmethod
    def _stages_keyboard() -> InlineKeyboardMarkup:
        rows: list[list[InlineKeyboardButton]] = []
        for spec in list_stage_specs():
            if spec["id"] == "full":
                continue
            rows.append([InlineKeyboardButton(str(spec["title_pt"]), callback_data=f"stage_{spec['id']}")])
        return InlineKeyboardMarkup(rows)

    @staticmethod
    def _exporters_keyboard() -> InlineKeyboardMarkup:
        rows = [
            [InlineKeyboardButton(f"📦 {exp['label_pt']}", callback_data=f"export_{exp['target']}")]
            for exp in list_exporters()
        ]
        return InlineKeyboardMarkup(rows)

    @staticmethod
    def _presets_keyboard() -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("🎬 Padrão YouTube (16:9)", callback_data="preset_youtube_16x9"),
                    InlineKeyboardButton("📱 Padrão Shorts (9:16)", callback_data="preset_shorts_9x16"),
                ],
                [
                    InlineKeyboardButton("🎛️ Abrir na UI (Web Studio)", callback_data="open_studio_link"),
                ],
                [
                    InlineKeyboardButton("🗑️ Cancelar", callback_data="cancel_project"),
                ],
            ]
        )

    def _load_brand_preset(self, key: str) -> str:
        presets_file = self.settings.base_dir / "brand_presets.json"
        if presets_file.exists():
            try:
                data = json.loads(presets_file.read_text(encoding="utf-8"))
                if key in data and isinstance(data[key], str):
                    return data[key]
            except Exception as exc:
                logger.warning("Falha ao ler brand_presets.json: %s", exc)
        return (
            "Formato 16:9 Clean Lo-Fi com grão 35mm, voz tratada, legendas Montserrat Bold branca, "
            "BGM Lo-Fi -22dB e hard cuts sutis."
            if key == "youtube_16x9"
            else "Formato 9:16 Reels Clean Lo-Fi com grão 35mm, voz tratada, legendas Montserrat Bold branca, BGM Lo-Fi -22dB."
        )

    async def _send_or_edit_status(
        self,
        update: Update,
        text: str,
        status_msg: Any | None = None,
    ) -> Any:
        if status_msg is not None:
            try:
                return await status_msg.edit_text(text)
            except BadRequest:
                return status_msg
        if update.effective_message:
            return await update.effective_message.reply_text(text)
        return None

    # ------------------------------------------------------------------
    # Comandos básicos
    # ------------------------------------------------------------------

    async def cmd_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        if not update.effective_message:
            return WAITING_VIDEO

        assets_info = self.assets_manager.summary_stats()
        await update.effective_message.reply_text(
            "🎬 *Editor de Vídeo Automatizado por IA*\n\n"
            "Envie um *vídeo bruto* (até 20 MB direto aqui no chat) ou cole um *link do Google Drive* "
            "para vídeos maiores / 4K.\n\n"
            "Depois, basta mandar suas instruções por *texto ou áudio* (ex: jump cut removendo pausas, "
            "formato 9:16 com legenda amarela estilo Reels, SFX e overlays).\n\n"
            f"📦 {assets_info}\n"
            f"⚙️ Motor de renderização: `{self.renderer.name}`\n\n"
            "Comandos úteis: `/status`, `/retomar`, `/desfazer`, `/resetar`, `/insumos`, `/sync_assets`, `/cancelar`",
            parse_mode="Markdown",
        )
        return WAITING_VIDEO

    async def cmd_status(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not update.effective_message or not update.effective_user:
            return
        project = self._load_project(update.effective_user.id)
        if not project:
            await update.effective_message.reply_text("Nenhum projeto ativo. Envie um vídeo ou link do Google Drive para começar.")
            return
        plan_info = (
            f"Duração pós-corte: {project.current_plan.edited_duration:.1f}s | "
            f"Formato: {project.current_plan.framing.aspect_ratio} | "
            f"Legenda: {project.current_plan.subtitles.style}"
            if project.current_plan
            else "Aguardando suas instruções de edição."
        )
        await update.effective_message.reply_text(
            f"📂 Projeto ativo: `{project.project_id}`\n"
            f"Vídeo original: {project.metadata.width}x{project.metadata.height} ({project.metadata.duration:.1f}s)\n"
            f"{plan_info}",
            parse_mode="Markdown",
        )

    async def cmd_insumos(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_message:
            await update.effective_message.reply_text(self.assets_manager.summary_stats())

    async def cmd_sync_assets(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not update.effective_message:
            return
        status = await update.effective_message.reply_text(
            "🔄 Sincronizando insumos das 14 pastas do Google Drive... Isso pode levar alguns minutos na primeira vez."
        )
        try:
            downloaded, total = await self.assets_manager.sync_from_drive_async(interactive=False)
            await status.edit_text(
                f"✅ Sincronização concluída!\n"
                f"Novos arquivos baixados: {downloaded}\n\n"
                f"{self.assets_manager.summary_stats()}"
            )
        except Exception as exc:
            logger.exception("Erro ao sincronizar insumos via Telegram")
            await status.edit_text(
                f"❌ Não foi possível sincronizar os insumos:\n{exc}\n\n"
                "Dica: se for a primeira autenticação OAuth, rode `python sync_assets.py` no terminal local."
            )

    async def cmd_cancel(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        if update.effective_user:
            self._cleanup_project(update.effective_user.id)
            self._busy_users.discard(update.effective_user.id)
        cancel_text = "🗑️ Projeto cancelado e arquivos temporários limpos. Envie um novo vídeo quando quiser!"
        if update.callback_query:
            try:
                await update.callback_query.answer("Projeto cancelado!")
            except BadRequest:
                pass
            msg = update.callback_query.message
            try:
                if msg and (msg.video or msg.document):
                    await update.callback_query.edit_message_caption(caption=cancel_text)
                else:
                    await update.callback_query.edit_message_text(cancel_text)
            except BadRequest:
                if update.effective_chat:
                    await context.bot.send_message(chat_id=update.effective_chat.id, text=cancel_text)
        elif update.effective_message:
            await update.effective_message.reply_text(cancel_text)
        return WAITING_VIDEO

    async def cmd_resume(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        """Retoma o projeto ativo salvo no SQLite (mesmo após reinício ou queda de rede)."""
        if not update.effective_user or not update.effective_message:
            return WAITING_VIDEO

        user_id = update.effective_user.id
        project = self._load_project(user_id)
        if not project:
            await update.effective_message.reply_text(
                "Nenhum projeto ativo no checkpoint. Envie um vídeo ou link do Google Drive para começar!"
            )
            return WAITING_VIDEO

        checkpoint = self.state_store.get_project_checkpoint(project.project_id) or {}
        stage = checkpoint.get("stage") or "TRANSCRIBED"
        preview_str = checkpoint.get("latest_preview_path") or project.latest_preview_path
        version_count = max(1, self.state_store.count_plan_versions(project.project_id))

        # Se já existe uma prévia 720p renderizada em disco, reenvia sem re-renderizar!
        if preview_str and Path(preview_str).is_file() and project.current_plan:
            preview_path = Path(preview_str)
            await update.effective_message.reply_text(
                f"♻️ Retomando projeto `{project.project_id}` (estágio: {stage}, v{version_count})...\n"
                "Reenviando a prévia 720p já renderizada sem gastar tempo renderizando de novo!"
            )
            caption = (
                f"♻️ Prévia 720p retomada (v{version_count})!\n\n"
                f"📋 Resumo: {project.current_plan.summary_pt}\n"
                f"• Duração: {project.metadata.duration:.1f}s → {project.current_plan.edited_duration:.1f}s\n\n"
                "Responda 'aprovar' para renderizar em 4K, envie novos ajustes ou use /desfazer!"
            )
            for attempt in range(1, 4):
                try:
                    with preview_path.open("rb") as video_file:
                        await update.effective_message.reply_video(
                            video=video_file,
                            caption=caption[:1024],
                            supports_streaming=True,
                            reply_markup=self._approval_keyboard(can_undo=version_count > 1),
                        )
                    break
                except (NetworkError, TimedOut):
                    if attempt == 3:
                        raise
                    await asyncio.sleep(2 * attempt)
            return WAITING_APPROVAL

        if project.current_plan:
            await update.effective_message.reply_text(
                f"♻️ Projeto `{project.project_id}` retomado (v{version_count}, estágio: {stage}).\n"
                "Envie um novo ajuste, responda 'aprovar' para renderizar em 4K ou use /desfazer.",
                reply_markup=self._approval_keyboard(can_undo=version_count > 1),
            )
            return WAITING_APPROVAL

        if Path(project.raw_video_path).is_file():
            await update.effective_message.reply_text(
                f"♻️ Projeto `{project.project_id}` retomado ({project.metadata.width}x{project.metadata.height}, "
                f"{project.metadata.duration:.1f}s).\n"
                "Envie suas instruções de edição ou escolha um preset abaixo:",
                reply_markup=self._presets_keyboard(),
            )
            return WAITING_INSTRUCTIONS

        await update.effective_message.reply_text(
            "⚠️ O vídeo bruto desse projeto não está mais em disco. Envie um novo vídeo para começar."
        )
        self.state_store.close_active_project(user_id, stage="CANCELLED")
        return WAITING_VIDEO

    async def cmd_reset(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        """Zera o plano de edição (EditPlan) mantendo o mesmo vídeo bruto e transcrição."""
        if not update.effective_user or not update.effective_message:
            return WAITING_VIDEO

        user_id = update.effective_user.id
        if user_id in self._busy_users:
            await update.effective_message.reply_text("⏳ Aguarde o processamento atual terminar.")
            return WAITING_APPROVAL

        project = self._load_project(user_id)
        if not project:
            await update.effective_message.reply_text(
                "Nenhum projeto ativo para resetar. Envie um vídeo ou link do Google Drive."
            )
            return WAITING_VIDEO

        if not Path(project.raw_video_path).is_file():
            await update.effective_message.reply_text(
                "⚠️ O vídeo bruto deste projeto não está mais em disco. Envie o vídeo novamente."
            )
            self.state_store.close_active_project(user_id, stage="CANCELLED")
            return WAITING_VIDEO

        if project.latest_preview_path:
            cleanup_paths(Path(project.latest_preview_path))
        self.state_store.reset_project_plans(project.project_id)

        await update.effective_message.reply_text(
            f"🔄 Edição resetada para o projeto `{project.project_id}`!\n"
            f"O vídeo bruto ({project.metadata.width}x{project.metadata.height}, {project.metadata.duration:.1f}s) "
            "e a transcrição foram preservados.\n\n"
            "📝 Envie suas novas instruções do zero ou escolha um preset abaixo:",
            reply_markup=self._presets_keyboard(),
        )
        return WAITING_INSTRUCTIONS

    async def handle_resume_or_prompt(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        """Retoma automaticamente o projeto do SQLite se o usuário mandar texto/áudio após reinício."""
        if not update.effective_user or not update.effective_message:
            return WAITING_VIDEO

        project = self._load_project(update.effective_user.id)
        if not project:
            await update.effective_message.reply_text(
                "Envie um vídeo (até 20 MB) ou um link do Google Drive para iniciar um novo projeto."
            )
            return WAITING_VIDEO

        if project.current_plan:
            return await self.handle_approval_or_adjustment(update, context)
        if Path(project.raw_video_path).is_file():
            return await self.handle_instructions(update, context)
        return await self.cmd_resume(update, context)

    # ------------------------------------------------------------------
    # Etapa 1: Recebimento do vídeo bruto (Telegram <= 20 MB ou Drive)
    # ------------------------------------------------------------------

    async def handle_video_input(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        if not update.effective_message or not update.effective_user:
            return WAITING_VIDEO

        user_id = update.effective_user.id
        if user_id in self._busy_users:
            await update.effective_message.reply_text("⏳ Já estou processando uma tarefa sua. Aguarde a conclusão.")
            return WAITING_VIDEO

        self._busy_users.add(user_id)
        status_msg = None
        raw_path: Path | None = None
        project_id = uuid.uuid4().hex[:10]
        project_persisted = False

        try:
            msg = update.effective_message
            # Caso A: Link do Google Drive
            if msg.text and is_google_drive_url(msg.text):
                status_msg = await self._send_or_edit_status(update, "📥 Baixando vídeo do Google Drive...")
                raw_path = await self.drive_client.download_video_from_url_async(
                    msg.text.strip(),
                    self.settings.temp_raw_dir / project_id,
                )
            # Caso B: Vídeo ou Documento de vídeo direto no Telegram
            elif msg.video or (msg.document and (msg.document.mime_type or "").startswith("video/")):
                media = msg.video or msg.document
                assert media is not None
                file_size = media.file_size or 0
                if file_size > TELEGRAM_MAX_DOWNLOAD_BYTES:
                    mb = file_size / (1024 * 1024)
                    await msg.reply_text(
                        f"⚠️ Esse vídeo tem *{mb:.1f} MB*, acima do limite de *20 MB* da API padrão do Telegram para download direto.\n\n"
                        "👉 Suba o vídeo no *Google Drive* e envie o link aqui neste chat que eu baixo automaticamente em qualidade original!",
                        parse_mode="Markdown",
                    )
                    return WAITING_VIDEO

                status_msg = await self._send_or_edit_status(update, "📥 Baixando vídeo do Telegram...")
                try:
                    tg_file = await media.get_file()
                except BadRequest as exc:
                    if "too big" in str(exc).lower():
                        await self._send_or_edit_status(
                            update,
                            "⚠️ O Telegram bloqueou o download direto por exceder 20 MB.\n"
                            "👉 Envie um link do Google Drive para este vídeo que eu baixo automaticamente!",
                            status_msg,
                        )
                        return WAITING_VIDEO
                    raise

                ext = Path(getattr(media, "file_name", None) or "input.mp4").suffix or ".mp4"
                raw_path = self.settings.temp_raw_dir / f"{project_id}{ext}"
                for attempt in range(1, 4):
                    try:
                        await tg_file.download_to_drive(custom_path=str(raw_path))
                        break
                    except (NetworkError, TimedOut) as exc:
                        if attempt == 3:
                            raise
                        logger.warning("Oscilação de rede no download (%d/3): %s — tentando novamente...", attempt, exc)
                        await asyncio.sleep(2)
                        tg_file = await media.get_file()
            else:
                await msg.reply_text(
                    "Envie um *vídeo* (até 20 MB) ou um *link do Google Drive* para iniciar um novo projeto.",
                    parse_mode="Markdown",
                )
                return WAITING_VIDEO

            # Limpa eventual projeto anterior do usuário
            self._cleanup_project(user_id)

            status_msg = await self._send_or_edit_status(update, "🔍 Analisando metadados do vídeo (FFprobe)...", status_msg)
            metadata = await probe_video_async(raw_path)

            if metadata.has_audio:
                status_msg = await self._send_or_edit_status(
                    update,
                    f"🎙️ Transcrevendo áudio com Faster-Whisper ({metadata.duration:.1f}s)...",
                    status_msg,
                )
                transcript = await self.transcriber.transcribe_video_async(raw_path)
            else:
                logger.info("Vídeo sem faixa de áudio (has_audio=False); pulando transcrição.")
                transcript = Transcript(
                    language=self.settings.whisper_language or "pt",
                    duration=metadata.duration,
                    full_text="",
                    segments=[],
                )

            project = self.state_store.create_project(
                project_id=project_id,
                user_id=user_id,
                raw_video_path=str(raw_path.resolve()),
                metadata=metadata,
                transcript=transcript,
            )
            project_persisted = True

            # Se o usuário já enviou as instruções na legenda (caption) do vídeo, processa direto!
            initial_caption = (msg.caption or "").strip()
            if len(initial_caption) >= 5:
                return await self._generate_preview_and_reply(update, project, initial_caption, status_msg)

            snippet = transcript.full_text[:280] + ("..." if len(transcript.full_text) > 280 else "")
            audio_note = snippet if snippet else "(vídeo mudo / sem fala detectada)"
            if status_msg:
                try:
                    await status_msg.delete()
                except BadRequest:
                    pass
            await msg.reply_text(
                f"✅ Vídeo pronto para edição!\n"
                f"• Resolução: {metadata.width}x{metadata.height} | Duração: {metadata.duration:.1f}s\n"
                f"• Áudio/Transcrição: {audio_note}\n\n"
                "📝 Envie suas instruções por texto ou áudio, ou clique em um dos padrões do seu Brand Kit abaixo:",
                reply_markup=self._presets_keyboard(),
            )
            return WAITING_INSTRUCTIONS

        except Exception as exc:
            logger.exception("Erro ao receber/processar vídeo bruto")
            if project_persisted:
                active = self._load_project(user_id)
                next_state = WAITING_APPROVAL if (active and active.current_plan) else WAITING_INSTRUCTIONS
                await self._send_or_edit_status(
                    update,
                    f"⚠️ Ocorreu uma falha após salvar seu projeto no checkpoint:\n{exc}\n\n"
                    "👉 Use /retomar para continuar exatamente de onde parou sem perder nada!",
                    status_msg,
                )
                return next_state
            cleanup_paths(raw_path)
            await self._send_or_edit_status(
                update,
                f"❌ Erro ao processar o vídeo:\n{exc}\n\nTente novamente ou envie um link do Google Drive.",
                status_msg,
            )
            return WAITING_VIDEO
        finally:
            self._busy_users.discard(user_id)

    # ------------------------------------------------------------------
    # Etapa 2 e 3: Instruções iniciais e loop iterativo de ajustes
    # ------------------------------------------------------------------

    async def _extract_user_instruction(self, update: Update, status_msg: Any | None) -> tuple[str, Any | None]:
        """Extrai instrução de texto ou transcreve mensagem de voz enviada no Telegram."""
        msg = update.effective_message
        assert msg is not None

        if msg.text:
            return msg.text.strip(), status_msg

        voice_or_audio = msg.voice or msg.audio
        if voice_or_audio:
            status_msg = await self._send_or_edit_status(update, "🎧 Transcrevendo sua mensagem de voz...", status_msg)
            tg_file = await voice_or_audio.get_file()
            ogg_path = self.settings.temp_raw_dir / f"voice_{uuid.uuid4().hex[:8]}.ogg"
            try:
                await tg_file.download_to_drive(custom_path=str(ogg_path))
                instruction = await self.transcriber.transcribe_voice_note_async(ogg_path)
                if not instruction:
                    raise RuntimeError("Não consegui entender fala no áudio enviado. Tente falar mais perto ou enviar texto.")
                return instruction, status_msg
            finally:
                cleanup_paths(ogg_path)

        raise RuntimeError("Envie suas instruções em texto ou mensagem de voz.")

    async def _render_preview_for_plan(
        self,
        update: Update,
        project: ProjectState,
        plan: EditPlan,
        status_msg: Any | None,
        *,
        version_number: int,
        is_undo: bool = False,
    ) -> int:
        status_msg = await self._send_or_edit_status(
            update,
            f"🎬 Gerando prévia 720p via {self.renderer.name} (v{version_number} — "
            f"{len(plan.segments)} trecho(s), {plan.edited_duration:.1f}s)...",
            status_msg,
        )

        preview_path = self.settings.temp_previews_dir / f"{project.project_id}_preview_v{version_number}_{uuid.uuid4().hex[:6]}.mp4"
        job_id = self.state_store.enqueue_render_job(
            project_id=project.project_id,
            quality="preview_720p",
            engine=self.renderer.name,
        )
        self.state_store.update_render_job(job_id, status="RUNNING")

        request = RenderRequest(
            project_id=project.project_id,
            input_video=Path(project.raw_video_path),
            output_video=preview_path,
            metadata=project.metadata,
            plan=plan,
            words=project.transcript.all_words(),
            quality="preview_720p",
            watermark_text=self.settings.watermark_text,
            use_nvenc=False,
        )

        try:
            render_result = await self.renderer.render(request)
            self.state_store.update_render_job(
                job_id,
                status="COMPLETED",
                engine=render_result.engine_used,
                output_path=str(render_result.output_path.resolve()),
            )
        except Exception as exc:
            self.state_store.update_render_job(job_id, status="FAILED", error_message=str(exc))
            raise

        if project.latest_preview_path:
            cleanup_paths(Path(project.latest_preview_path))

        self.state_store.update_checkpoint(
            project.project_id,
            stage="PREVIEW_READY",
            latest_preview_path=str(render_result.output_path.resolve()),
        )

        status_msg = await self._send_or_edit_status(update, "📤 Enviando prévia 720p no chat...", status_msg)

        engine_note = (
            f"{render_result.engine_used} (fallback automático)"
            if render_result.used_fallback
            else render_result.engine_used
        )
        header = (
            f"↩️ Versão anterior restaurada (v{version_number})!"
            if is_undo
            else f"✨ Prévia 720p pronta (v{version_number})!"
        )
        framed_note = (
            f" | Card={plan.framed_card.background_preset}({plan.framed_card.resolved_background_color()})"
            if plan.framed_card.enabled
            else ""
        )
        caption = (
            f"{header}\n\n"
            f"📋 Resumo: {plan.summary_pt}\n"
            f"• Duração: {project.metadata.duration:.1f}s → {plan.edited_duration:.1f}s ({len(plan.segments)} corte(s))\n"
            f"• Formato: {plan.framing.aspect_ratio}{framed_note} | Legenda: {plan.subtitles.style} | Motor: {engine_note}\n"
            f"• Visual/Áudio: Lo-Fi={plan.color_grade.preset}, Grão35mm={plan.color_grade.film_grain_35mm}, "
            f"Voz={plan.audio_polish.warm_voice_eq}, ZoomAlt={plan.framing.alternate_cut_zoom}\n"
            f"• Insumos: {len(plan.audio_cues)} áudio(s), {len(plan.visual_cues)} visual(is), "
            f"{len(plan.text_overlays)} texto(s), {len(plan.camera_cues)} câmera(s), {len(plan.retro_windows)} janela(s) retrô\n\n"
            "Responda 'aprovar' (ou clique no botão abaixo) para renderizar em 4K e subir no Google Drive, "
            "envie novos ajustes por texto/áudio ou use /desfazer!"
        )

        assert update.effective_message is not None
        for attempt in range(1, 4):
            try:
                with render_result.output_path.open("rb") as video_file:
                    await update.effective_message.reply_video(
                        video=video_file,
                        width=render_result.width,
                        height=render_result.height,
                        caption=caption[:1024],
                        supports_streaming=True,
                        reply_markup=self._approval_keyboard(can_undo=version_number > 1),
                    )
                break
            except (NetworkError, TimedOut) as exc:
                if attempt == 3:
                    raise
                logger.warning(
                    "Oscilação de rede ao enviar prévia no Telegram (%d/3): %s — tentando novamente...",
                    attempt,
                    exc,
                )
                await asyncio.sleep(2 * attempt)

        if status_msg:
            try:
                await status_msg.delete()
            except BadRequest:
                pass

        return WAITING_APPROVAL

    async def _generate_preview_and_reply(
        self,
        update: Update,
        project: ProjectState,
        instruction: str,
        status_msg: Any | None,
        *,
        stage: EditStage = "full",
    ) -> int:
        stage_label = f" ({stage})" if stage != "full" else ""
        status_msg = await self._send_or_edit_status(
            update,
            f"🤖 Gemini criando plano de edição{stage_label}...\nPedido: \"{instruction[:160]}\"",
            status_msg,
        )

        plan = await self.ai_director.create_edit_plan_async(
            transcript=project.transcript,
            metadata=project.metadata,
            user_instruction=instruction,
            previous_plan=project.current_plan,
            instruction_history=project.instruction_history,
            stage=stage,
        )
        all_words = project.transcript.all_words()
        plan = await asyncio.to_thread(
            refine_edit_plan_cuts,
            plan,
            Path(project.raw_video_path),
            all_words,
            project.metadata.duration,
        )
        plan = snap_impact_cues_to_words(plan, all_words)
        version_number = self.state_store.save_plan_version(
            project.project_id,
            instruction,
            plan,
            stage=stage,
        )
        project.current_plan = plan
        project.instruction_history.append(instruction)

        return await self._render_preview_for_plan(
            update,
            project,
            plan,
            status_msg,
            version_number=version_number,
        )

    async def cmd_studio(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not update.effective_user or not update.effective_message:
            return
        project = self._load_project(update.effective_user.id)
        url = self.settings.studio_public_url(project.project_id if project else None)
        await update.effective_message.reply_text(
            "🎛️ *Web Studio em Tempo Real*\n\n"
            f"Link (PC, tablet ou celular no Wi-Fi de casa):\n{url}\n\n"
            "Certifique-se de que `python web_api.py` está rodando no PC.",
            parse_mode="Markdown",
        )

    async def cmd_stage(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        if not update.effective_user or not update.effective_message:
            return WAITING_VIDEO
        project = self._load_project(update.effective_user.id)
        if not project:
            await update.effective_message.reply_text("Nenhum projeto ativo. Envie um vídeo primeiro.")
            return WAITING_VIDEO

        args = context.args or []
        if args:
            stage_id = args[0].strip().lower()
            try:
                spec = get_stage_spec(stage_id)
            except ValueError as exc:
                await update.effective_message.reply_text(f"❌ {exc}", reply_markup=self._stages_keyboard())
                return WAITING_APPROVAL if project.current_plan else WAITING_INSTRUCTIONS
            instruction = " ".join(args[1:]).strip() or spec.default_instruction
            self._busy_users.add(update.effective_user.id)
            try:
                return await self._generate_preview_and_reply(
                    update, project, instruction, None, stage=spec.id
                )
            finally:
                self._busy_users.discard(update.effective_user.id)

        await update.effective_message.reply_text(
            "🧩 *Edição em Etapas (Staged Workflow)*\n"
            "Escolha qual etapa rodar agora (as etapas já aprovadas são preservadas):",
            parse_mode="Markdown",
            reply_markup=self._stages_keyboard(),
        )
        return WAITING_APPROVAL if project.current_plan else WAITING_INSTRUCTIONS

    async def cmd_export(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not update.effective_user or not update.effective_message:
            return
        project = self._load_project(update.effective_user.id)
        if not project or not project.current_plan:
            await update.effective_message.reply_text(
                "Nenhum `EditPlan` ativo para exportar. Gere pelo menos a Etapa 1 (cortes) primeiro."
            )
            return
        await update.effective_message.reply_text(
            "📦 *Exportar Projeto (CapCut / Editores Externos)*\n"
            "Escolha o formato de saída:",
            parse_mode="Markdown",
            reply_markup=self._exporters_keyboard(),
        )

    async def _run_export_callback(self, update: Update, target: ExportTarget) -> None:
        if not update.effective_user or not update.callback_query:
            return
        project = self._load_project(update.effective_user.id)
        if not project or not project.current_plan:
            await update.callback_query.message.reply_text("Nenhum projeto com plano ativo para exportar.")
            return
        status_msg = await update.callback_query.message.reply_text(f"📦 Exportando ({target})...")
        try:
            exporter = create_exporter(target, self.settings, self.assets_manager)
            res = await exporter.export(
                ExportRequest(
                    project_id=project.project_id,
                    raw_video_path=Path(project.raw_video_path),
                    metadata=project.metadata,
                    transcript=project.transcript,
                    plan=project.current_plan,
                    output_dir=self.settings.temp_exports_dir,
                )
            )
            warn_text = "\n\n⚠️ Avisos:\n- " + "\n- ".join(res.warnings) if res.warnings else ""
            await status_msg.edit_text(f"✅ Exportação `{target}` concluída!\n\n{res.instructions_pt}{warn_text}")
        except Exception as exc:
            logger.exception("Erro ao exportar projeto (%s)", target)
            await status_msg.edit_text(f"❌ Erro ao exportar ({target}):\n{exc}")

    async def cmd_undo(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        if not update.effective_user:
            return WAITING_VIDEO

        user_id = update.effective_user.id
        project = self._load_project(user_id)
        if not project or not project.current_plan:
            if update.effective_message:
                await update.effective_message.reply_text("Nenhum projeto ativo para desfazer.")
            return WAITING_VIDEO

        if user_id in self._busy_users:
            if update.effective_message:
                await update.effective_message.reply_text("⏳ Aguarde o processamento atual terminar.")
            return WAITING_APPROVAL

        reverted = self.state_store.undo_last_plan_version(project.project_id)
        if reverted is None:
            if update.effective_message:
                await update.effective_message.reply_text(
                    "ℹ️ Você já está na primeira versão (v1) deste projeto — não há ajuste anterior para desfazer."
                )
            return WAITING_APPROVAL

        version_number, prev_plan = reverted
        self._busy_users.add(user_id)
        status_msg = None
        try:
            status_msg = await self._send_or_edit_status(
                update,
                f"↩️ Voltando para a versão v{version_number} do plano de edição...",
            )
            return await self._render_preview_for_plan(
                update,
                project,
                prev_plan,
                status_msg,
                version_number=version_number,
                is_undo=True,
            )
        except Exception as exc:
            logger.exception("Erro ao desfazer versão do plano")
            await self._send_or_edit_status(update, f"❌ Erro ao desfazer ajuste:\n{exc}", status_msg)
            return WAITING_APPROVAL
        finally:
            self._busy_users.discard(user_id)

    async def handle_instructions(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        if not update.effective_user or not update.effective_message:
            return WAITING_VIDEO

        user_id = update.effective_user.id
        project = self._load_project(user_id)
        if not project:
            await update.effective_message.reply_text("Nenhum vídeo carregado. Envie um vídeo ou link do Google Drive primeiro.")
            return WAITING_VIDEO

        if user_id in self._busy_users:
            await update.effective_message.reply_text("⏳ Aguarde o processamento atual terminar.")
            return WAITING_INSTRUCTIONS

        self._busy_users.add(user_id)
        status_msg = None
        try:
            instruction, status_msg = await self._extract_user_instruction(update, status_msg)
            norm = instruction.strip().lower()
            if norm in {"padrão", "padrao", "default", "padrão 16:9", "padrao 16:9", "16:9"}:
                instruction = self._load_brand_preset("youtube_16x9")
            elif norm in {"padrão 9:16", "padrao 9:16", "shorts", "reels", "9:16"}:
                instruction = self._load_brand_preset("shorts_9x16")
            return await self._generate_preview_and_reply(update, project, instruction, status_msg)
        except FFmpegError as exc:
            logger.error("Erro FFmpeg na prévia: %s", exc)
            await self._send_or_edit_status(update, f"❌ Erro no FFmpeg ao gerar prévia:\n{exc}", status_msg)
            return WAITING_INSTRUCTIONS
        except Exception as exc:
            logger.exception("Erro ao gerar prévia")
            await self._send_or_edit_status(update, f"❌ Erro ao processar seu pedido:\n{exc}", status_msg)
            return WAITING_INSTRUCTIONS
        finally:
            self._busy_users.discard(user_id)

    async def handle_approval_or_adjustment(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        if not update.effective_user or not update.effective_message:
            return WAITING_VIDEO

        user_id = update.effective_user.id
        project = self._load_project(user_id)
        if not project or not project.current_plan:
            await update.effective_message.reply_text("Projeto expirado ou inexistente. Envie um novo vídeo para começar.")
            return WAITING_VIDEO

        if user_id in self._busy_users:
            await update.effective_message.reply_text("⏳ Já estou trabalhando na sua solicitação. Aguarde...")
            return WAITING_APPROVAL

        self._busy_users.add(user_id)
        status_msg = None
        try:
            instruction, status_msg = await self._extract_user_instruction(update, status_msg)
            normalized = instruction.strip().lower().strip(".! ")
            if normalized in APPROVE_KEYWORDS:
                return await self._render_4k_and_upload(update, project, status_msg)

            # Loop iterativo de ajustes sobre o mesmo vídeo bruto
            return await self._generate_preview_and_reply(update, project, instruction, status_msg)
        except FFmpegError as exc:
            logger.error("Erro FFmpeg no ajuste/render: %s", exc)
            await self._send_or_edit_status(update, f"❌ Erro no FFmpeg:\n{exc}", status_msg)
            return WAITING_APPROVAL
        except Exception as exc:
            logger.exception("Erro durante aprovação/ajuste")
            await self._send_or_edit_status(update, f"❌ Erro:\n{exc}", status_msg)
            return WAITING_APPROVAL
        finally:
            self._busy_users.discard(user_id)

    async def handle_preset_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        query = update.callback_query
        if not query or not update.effective_user:
            return WAITING_INSTRUCTIONS

        await query.answer()
        if query.data == "cancel_project":
            return await self.cmd_cancel(update, context)

        if query.data == "open_studio_link":
            project = self._load_project(update.effective_user.id)
            url = self.settings.studio_public_url(project.project_id if project else None)
            if query.message:
                await query.message.reply_text(
                    f"🎛️ Abra direto na UI (PC, tablet ou celular no Wi-Fi):\n{url}"
                )
            return WAITING_INSTRUCTIONS

        if query.data and query.data.startswith("stage_"):
            stage_id = query.data.removeprefix("stage_")
            project = self._load_project(update.effective_user.id)
            if not project:
                await query.edit_message_text("Projeto não encontrado. Envie um novo vídeo.")
                return WAITING_VIDEO
            spec = get_stage_spec(stage_id)
            self._busy_users.add(update.effective_user.id)
            status_msg = await query.edit_message_text(f"🧩 Executando {spec.title_pt}...")
            try:
                return await self._generate_preview_and_reply(
                    update, project, spec.default_instruction, status_msg, stage=spec.id
                )
            finally:
                self._busy_users.discard(update.effective_user.id)

        preset_map = {
            "preset_youtube_16x9": ("youtube_16x9", "🎬 Aplicando Padrão YouTube (16:9)..."),
            "preset_shorts_9x16": ("shorts_9x16", "📱 Aplicando Padrão Shorts/Reels (9:16)..."),
        }
        if query.data not in preset_map:
            return WAITING_INSTRUCTIONS

        user_id = update.effective_user.id
        project = self._load_project(user_id)
        if not project:
            await query.edit_message_text("Projeto não encontrado. Envie um novo vídeo.")
            return WAITING_VIDEO
        if user_id in self._busy_users:
            return WAITING_INSTRUCTIONS

        preset_key, label = preset_map[query.data]
        instruction = self._load_brand_preset(preset_key)
        self._busy_users.add(user_id)
        status_msg = await query.edit_message_text(label)
        try:
            return await self._generate_preview_and_reply(update, project, instruction, status_msg)
        except Exception as exc:
            logger.exception("Erro ao aplicar preset do brand kit")
            await self._send_or_edit_status(update, f"❌ Erro ao aplicar padrão:\n{exc}", status_msg)
            return WAITING_INSTRUCTIONS
        finally:
            self._busy_users.discard(user_id)

    async def handle_callback_query(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        query = update.callback_query
        if not query or not update.effective_user:
            return WAITING_APPROVAL

        await query.answer()
        if query.data == "cancel_project":
            return await self.cmd_cancel(update, context)

        if query.data == "undo_plan":
            return await self.cmd_undo(update, context)

        if query.data == "open_studio_link":
            project = self._load_project(update.effective_user.id)
            url = self.settings.studio_public_url(project.project_id if project else None)
            await query.message.reply_text(f"🎛️ Abra no Web Studio (PC/Tablet/Celular):\n{url}")
            return WAITING_APPROVAL

        if query.data == "open_export_menu":
            await query.message.reply_text(
                "📦 Escolha o formato de exportação:",
                reply_markup=self._exporters_keyboard(),
            )
            return WAITING_APPROVAL

        if query.data and query.data.startswith("export_"):
            target = query.data.removeprefix("export_")
            if target in {"clean_bundle", "capcut_local", "capcut_cloud"}:
                await self._run_export_callback(update, target)  # type: ignore[arg-type]
            return WAITING_APPROVAL

        if query.data and query.data.startswith("stage_"):
            stage_id = query.data.removeprefix("stage_")
            project = self._load_project(update.effective_user.id)
            if not project:
                await query.message.reply_text("Projeto não encontrado. Envie um novo vídeo.")
                return WAITING_VIDEO
            spec = get_stage_spec(stage_id)
            self._busy_users.add(update.effective_user.id)
            try:
                status_msg = await query.message.reply_text(f"🧩 Executando {spec.title_pt}...")
                return await self._generate_preview_and_reply(
                    update, project, spec.default_instruction, status_msg, stage=spec.id
                )
            finally:
                self._busy_users.discard(update.effective_user.id)

        if query.data == "approve_4k":
            user_id = update.effective_user.id
            project = self._load_project(user_id)
            if not project or not project.current_plan:
                await query.edit_message_caption(caption="Projeto não encontrado. Envie um novo vídeo.")
                return WAITING_VIDEO
            if user_id in self._busy_users:
                return WAITING_APPROVAL

            self._busy_users.add(user_id)
            try:
                status_msg = await query.message.reply_text("🚀 Aprovado! Iniciando renderização final em 4K...")
                return await self._render_4k_and_upload(update, project, status_msg)
            except Exception as exc:
                logger.exception("Erro ao aprovar via botão")
                await query.message.reply_text(f"❌ Erro ao renderizar/enviar 4K:\n{exc}")
                return WAITING_APPROVAL
            finally:
                self._busy_users.discard(user_id)

        return WAITING_APPROVAL

    # ------------------------------------------------------------------
    # Etapa 4: Render 4K + Upload para Google Drive + Limpeza automática
    # ------------------------------------------------------------------

    async def _render_4k_and_upload(
        self,
        update: Update,
        project: ProjectState,
        status_msg: Any | None,
    ) -> int:
        assert project.current_plan is not None
        plan = project.current_plan

        checkpoint = self.state_store.get_project_checkpoint(project.project_id)
        reused_4k: Path | None = None
        if checkpoint and checkpoint.get("stage") == "RENDERED_4K" and checkpoint.get("final_4k_path"):
            candidate = Path(str(checkpoint["final_4k_path"]))
            if candidate.is_file():
                reused_4k = candidate

        if reused_4k is not None:
            final_path = reused_4k
            final_filename = final_path.name
            target_w, target_h = (2160, 3840) if plan.framing.aspect_ratio == "9:16" else (3840, 2160)
            status_msg = await self._send_or_edit_status(
                update,
                f"♻️ Checkpoint encontrado! Reaproveitando vídeo 4K já renderizado ({final_filename})...",
                status_msg,
            )
        else:
            status_msg = await self._send_or_edit_status(
                update,
                f"🎬 Renderizando versão final em 4K via {self.renderer.name}...\n"
                "Isso pode levar alguns minutos dependendo da duração do vídeo.",
                status_msg,
            )

            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            final_filename = f"editado_4k_{timestamp}_{project.project_id}.mp4"
            final_path = self.settings.temp_final_dir / final_filename

            job_id = self.state_store.enqueue_render_job(
                project_id=project.project_id,
                quality="final_4k",
                engine=self.renderer.name,
            )
            self.state_store.update_render_job(job_id, status="RUNNING")

            async def _on_4k_progress(pct: int) -> None:
                nonlocal status_msg
                status_msg = await self._send_or_edit_status(
                    update,
                    f"🎬 Renderizando versão final em 4K via {self.renderer.name}... {pct}%",
                    status_msg,
                )

            request = RenderRequest(
                project_id=project.project_id,
                input_video=Path(project.raw_video_path),
                output_video=final_path,
                metadata=project.metadata,
                plan=plan,
                words=project.transcript.all_words(),
                quality="final_4k",
                watermark_text=self.settings.watermark_text,
                use_nvenc=self.settings.use_nvenc,
            )

            try:
                render_result = await self.renderer.render(
                    request,
                    progress_callback=_on_4k_progress,
                )
                self.state_store.update_render_job(
                    job_id,
                    status="COMPLETED",
                    engine=render_result.engine_used,
                    output_path=str(render_result.output_path.resolve()),
                )
            except Exception as exc:
                self.state_store.update_render_job(job_id, status="FAILED", error_message=str(exc))
                raise

            final_path = render_result.output_path
            target_w, target_h = render_result.width, render_result.height
            self.state_store.update_checkpoint(
                project.project_id,
                stage="RENDERED_4K",
                final_4k_path=str(final_path.resolve()),
            )

        size_mb = final_path.stat().st_size / (1024 * 1024)

        # Upload automático para Google Drive
        if self.settings.google_drive_token_file.exists():
            status_msg = await self._send_or_edit_status(
                update,
                f"☁️ Render 4K concluído ({size_mb:.1f} MB)! Fazendo upload para o Google Drive...",
                status_msg,
            )
            try:
                def _on_upload_pct(pct: int) -> None:
                    if pct % 10 == 0 or pct == 100:
                        logger.info("Progresso Upload Google Drive (4K): %d%%", pct)

                _, web_link = await self.drive_client.upload_video_4k_async(
                    final_path,
                    remote_name=final_filename,
                    progress_callback=_on_upload_pct,
                )
                await self._send_or_edit_status(
                    update,
                    f"🎉 Vídeo final 4K pronto e salvo no Google Drive!\n\n"
                    f"• Arquivo: {final_filename}\n"
                    f"• Resolução: {target_w}x{target_h} | Tamanho: {size_mb:.1f} MB\n"
                    f"• Link no Drive: {web_link}\n\n"
                    "🧹 Arquivos temporários locais limpos. Envie um novo vídeo quando quiser!",
                    status_msg,
                )
                self._cleanup_project(project.user_id, delete_final_file=final_path, stage="UPLOADED")
                return WAITING_VIDEO
            except Exception as exc:
                logger.exception("Falha ao subir vídeo 4K para o Google Drive")
                await self._send_or_edit_status(
                    update,
                    f"⚠️ Vídeo 4K renderizado ({size_mb:.1f} MB), mas falhou o upload para o Google Drive:\n{exc}\n\n"
                    f"📁 O arquivo foi preservado em checkpoint local:\n{final_path}\n"
                    "Envie 'aprovar' novamente para tentar apenas o upload sem re-renderizar!",
                    status_msg,
                )
                return WAITING_APPROVAL

        # Fallback caso o usuário ainda não tenha autenticado o Google Drive OAuth
        if final_path.stat().st_size <= TELEGRAM_MAX_UPLOAD_BYTES and update.effective_message:
            status_msg = await self._send_or_edit_status(
                update,
                f"📤 Google Drive OAuth não configurado; enviando 4K ({size_mb:.1f} MB) como documento no Telegram...",
                status_msg,
            )
            with final_path.open("rb") as doc_file:
                await update.effective_message.reply_document(
                    document=doc_file,
                    filename=final_filename,
                    caption=f"🎉 Vídeo 4K pronto ({target_w}x{target_h}, {size_mb:.1f} MB)!",
                )
            self._cleanup_project(project.user_id, delete_final_file=final_path)
        else:
            await self._send_or_edit_status(
                update,
                f"🎉 Vídeo 4K pronto ({target_w}x{target_h}, {size_mb:.1f} MB)!\n\n"
                f"Como o Google Drive OAuth (`token.json`) ainda não está configurado e o arquivo excede 50 MB, "
                f"ele foi salvo localmente em:\n`{final_path}`\n\n"
                "Dica: rode `python sync_assets.py` para ativar o upload automático para o Google Drive.",
                status_msg,
            )
            self._cleanup_project(project.user_id, delete_final_file=None)

        return WAITING_VIDEO

    # ------------------------------------------------------------------
    # Montagem da aplicação Telegram
    # ------------------------------------------------------------------

    def build_application(self) -> Application:
        app = (
            Application.builder()
            .token(self.settings.telegram_bot_token)
            .connect_timeout(30)
            .read_timeout(120)
            .write_timeout(120)
            .media_write_timeout(180)
            .build()
        )

        warnings.filterwarnings("ignore", category=PTBUserWarning, message=r".*per_message=False.*")
        conv_handler = ConversationHandler(
            entry_points=[
                CommandHandler("start", self._authorized_only(self.cmd_start)),
                CommandHandler("retomar", self._authorized_only(self.cmd_resume)),
                CommandHandler("resetar", self._authorized_only(self.cmd_reset)),
                CommandHandler("cancelar", self._authorized_only(self.cmd_cancel)),
                CommandHandler("etapa", self._authorized_only(self.cmd_stage)),
                CallbackQueryHandler(self._authorized_only(self.cmd_cancel), pattern="^cancel_project$"),
                MessageHandler(
                    (filters.VIDEO | filters.Document.VIDEO | filters.Regex(r"drive\.google\.com")),
                    self._authorized_only(self.handle_video_input),
                ),
                MessageHandler(
                    ((filters.TEXT & ~filters.COMMAND) | filters.VOICE | filters.AUDIO),
                    self._authorized_only(self.handle_resume_or_prompt),
                ),
            ],
            states={
                WAITING_VIDEO: [
                    CommandHandler("retomar", self._authorized_only(self.cmd_resume)),
                    CommandHandler("resetar", self._authorized_only(self.cmd_reset)),
                    MessageHandler(
                        (filters.VIDEO | filters.Document.VIDEO | filters.Regex(r"drive\.google\.com")),
                        self._authorized_only(self.handle_video_input),
                    ),
                    MessageHandler(
                        ((filters.TEXT & ~filters.COMMAND) | filters.VOICE | filters.AUDIO),
                        self._authorized_only(self.handle_resume_or_prompt),
                    ),
                ],
                WAITING_INSTRUCTIONS: [
                    CommandHandler("retomar", self._authorized_only(self.cmd_resume)),
                    CommandHandler("resetar", self._authorized_only(self.cmd_reset)),
                    CommandHandler("etapa", self._authorized_only(self.cmd_stage)),
                    CallbackQueryHandler(self._authorized_only(self.handle_preset_callback)),
                    MessageHandler(
                        ((filters.TEXT & ~filters.COMMAND) | filters.VOICE | filters.AUDIO),
                        self._authorized_only(self.handle_instructions),
                    ),
                ],
                WAITING_APPROVAL: [
                    CommandHandler("retomar", self._authorized_only(self.cmd_resume)),
                    CommandHandler("desfazer", self._authorized_only(self.cmd_undo)),
                    CommandHandler("resetar", self._authorized_only(self.cmd_reset)),
                    CommandHandler("etapa", self._authorized_only(self.cmd_stage)),
                    CallbackQueryHandler(self._authorized_only(self.handle_callback_query)),
                    MessageHandler(
                        ((filters.TEXT & ~filters.COMMAND) | filters.VOICE | filters.AUDIO),
                        self._authorized_only(self.handle_approval_or_adjustment),
                    ),
                ],
            },
            fallbacks=[
                CommandHandler("cancelar", self._authorized_only(self.cmd_cancel)),
                CommandHandler("start", self._authorized_only(self.cmd_start)),
                CallbackQueryHandler(self._authorized_only(self.cmd_cancel), pattern="^cancel_project$"),
            ],
            allow_reentry=False,
        )

        app.add_handler(CommandHandler("status", self._authorized_only(self.cmd_status)))
        app.add_handler(CommandHandler("insumos", self._authorized_only(self.cmd_insumos)))
        app.add_handler(CommandHandler("sync_assets", self._authorized_only(self.cmd_sync_assets)))
        app.add_handler(CommandHandler("studio", self._authorized_only(self.cmd_studio)))
        app.add_handler(CommandHandler("exportar", self._authorized_only(self.cmd_export)))
        app.add_handler(conv_handler)

        async def _on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
            if isinstance(context.error, (NetworkError, TimedOut)):
                logger.warning("Oscilação temporária de rede no Telegram polling: %s", context.error)
                return
            logger.exception("Erro não tratado no Telegram Application", exc_info=context.error)

        app.add_error_handler(_on_error)
        return app


def main() -> int:
    try:
        ensure_ffmpeg_available()
        settings = load_settings(require_secrets=True)
    except Exception as exc:
        print(f"\n[ERRO DE INICIALIZAÇÃO]\n{exc}\n")
        return 1

    setup_logging(settings.log_level)
    logger.info("Iniciando Telegram AI Video Editor Bot (acesso restrito ao usuário autorizado)...")

    bot_app = EditorBotApp(settings)
    application = bot_app.build_application()
    application.run_polling(allowed_updates=Update.ALL_TYPES)
    return 0


if __name__ == "__main__":
    sys.exit(main())
