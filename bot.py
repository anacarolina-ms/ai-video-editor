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
from collections.abc import Awaitable, Callable
from datetime import datetime
from functools import wraps
from pathlib import Path
from typing import Any

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.error import BadRequest, NetworkError, TimedOut
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

from ai_director import AIDirector
from assets_manager import AssetsManager
from check_env import ensure_ffmpeg_available
from config import (
    TELEGRAM_MAX_DOWNLOAD_BYTES,
    TELEGRAM_MAX_UPLOAD_BYTES,
    Settings,
    cleanup_paths,
    load_settings,
    setup_logging,
)
from drive_client import GoogleDriveClient, is_google_drive_url
from models import ProjectState, Transcript
from subtitle_builder import build_ass_subtitles, snap_impact_cues_to_words
from transcriber import Transcriber
from video_engine import (
    FFmpegError,
    compute_target_resolution,
    probe_video_async,
    render_video_async,
)

logger = logging.getLogger(__name__)

# Estados da conversa
WAITING_VIDEO, WAITING_INSTRUCTIONS, WAITING_APPROVAL = range(3)

APPROVE_KEYWORDS = {"aprovar", "aprovado", "aprova", "pode renderizar", "renderizar 4k", "confirmar"}


class EditorBotApp:
    """Encapsula dependências e handlers do bot editor de vídeo."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.drive_client = GoogleDriveClient(settings)
        self.assets_manager = AssetsManager(settings, drive_client=self.drive_client)
        self.transcriber = Transcriber(settings)
        self.ai_director = AIDirector(settings, self.assets_manager)
        self._busy_users: set[int] = set()

    def _project_file(self, user_id: int) -> Path:
        return self.settings.temp_projects_dir / f"project_{user_id}.json"

    def _load_project(self, user_id: int) -> ProjectState | None:
        path = self._project_file(user_id)
        if not path.exists():
            return None
        try:
            return ProjectState.load(path)
        except Exception as exc:
            logger.warning("Projeto corrompido para %s: %s", user_id, exc)
            return None

    def _cleanup_project(self, user_id: int, *, delete_final_file: Path | None = None) -> None:
        project = self._load_project(user_id)
        paths_to_clean: list[Path | None] = [self._project_file(user_id), delete_final_file]
        if project:
            paths_to_clean.append(Path(project.raw_video_path))
            if project.latest_preview_path:
                paths_to_clean.append(Path(project.latest_preview_path))
            # Remove legendas temporárias do projeto
            for sub_file in self.settings.temp_previews_dir.glob(f"{project.project_id}_*.ass"):
                paths_to_clean.append(sub_file)
            for sub_file in self.settings.temp_final_dir.glob(f"{project.project_id}_*.ass"):
                paths_to_clean.append(sub_file)
        if self.settings.auto_cleanup_temp:
            cleanup_paths(*paths_to_clean)
        else:
            # Remove apenas o arquivo de estado para liberar o próximo projeto
            cleanup_paths(self._project_file(user_id))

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
    def _approval_keyboard() -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("✅ Aprovar e Subir 4K pro Drive", callback_data="approve_4k"),
                ],
                [
                    InlineKeyboardButton("🗑️ Cancelar Projeto", callback_data="cancel_project"),
                ],
            ]
        )

    @staticmethod
    def _presets_keyboard() -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("🎬 Padrão YouTube (16:9)", callback_data="preset_youtube_16x9"),
                    InlineKeyboardButton("📱 Padrão Shorts (9:16)", callback_data="preset_shorts_9x16"),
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
            f"📦 {assets_info}\n\n"
            "Comandos úteis: `/status`, `/insumos`, `/sync_assets`, `/cancelar`",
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

            project = ProjectState(
                project_id=project_id,
                user_id=user_id,
                raw_video_path=str(raw_path.resolve()),
                metadata=metadata,
                transcript=transcript,
            )
            project.save(self._project_file(user_id))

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

    async def _generate_preview_and_reply(
        self,
        update: Update,
        project: ProjectState,
        instruction: str,
        status_msg: Any | None,
    ) -> int:
        status_msg = await self._send_or_edit_status(
            update,
            f"🤖 Gemini criando plano de edição...\n_Pedido: \"{instruction[:160]}\"_",
            status_msg,
        )

        plan = await self.ai_director.create_edit_plan_async(
            transcript=project.transcript,
            metadata=project.metadata,
            user_instruction=instruction,
            previous_plan=project.current_plan,
            instruction_history=project.instruction_history,
        )
        plan = snap_impact_cues_to_words(plan, project.transcript.all_words())

        target_w, target_h = compute_target_resolution(
            project.metadata,
            plan.framing.aspect_ratio,
            "preview_720p",
        )
        sub_path = self.settings.temp_previews_dir / f"{project.project_id}_{uuid.uuid4().hex[:6]}.ass"
        built_sub = build_ass_subtitles(
            words=project.transcript.all_words(),
            segments=plan.segments,
            config=plan.subtitles,
            play_res_x=target_w,
            play_res_y=target_h,
            output_path=sub_path,
            text_overlays=plan.text_overlays,
            subtitle_replacements=plan.subtitle_replacements,
            intro_card=plan.intro_card,
            watermark_text=self.settings.watermark_text,
        )

        status_msg = await self._send_or_edit_status(
            update,
            f"🎬 Gerando prévia rápida em 720p ({len(plan.segments)} trecho(s), {plan.edited_duration:.1f}s)...",
            status_msg,
        )

        preview_path = self.settings.temp_previews_dir / f"{project.project_id}_preview_{uuid.uuid4().hex[:6]}.mp4"
        await render_video_async(
            input_video=Path(project.raw_video_path),
            output_video=preview_path,
            meta=project.metadata,
            plan=plan,
            quality="preview_720p",
            assets_manager=self.assets_manager,
            subtitle_path=built_sub,
            use_nvenc=False,
        )

        # Remove prévia anterior se existir
        if project.latest_preview_path:
            cleanup_paths(Path(project.latest_preview_path))

        project.current_plan = plan
        project.latest_preview_path = str(preview_path.resolve())
        project.instruction_history.append(instruction)
        project.save(self._project_file(project.user_id))

        status_msg = await self._send_or_edit_status(update, "📤 Enviando prévia 720p no chat...", status_msg)

        caption = (
            f"✨ Prévia 720p pronta!\n\n"
            f"📋 Resumo: {plan.summary_pt}\n"
            f"• Duração: {project.metadata.duration:.1f}s → {plan.edited_duration:.1f}s ({len(plan.segments)} corte(s))\n"
            f"• Formato: {plan.framing.aspect_ratio} | Legenda: {plan.subtitles.style}\n"
            f"• Visual/Áudio: Lo-Fi={plan.color_grade.preset}, Grão35mm={plan.color_grade.film_grain_35mm}, "
            f"Voz={plan.audio_polish.warm_voice_eq}, ZoomAlt={plan.framing.alternate_cut_zoom}\n"
            f"• Insumos: {len(plan.audio_cues)} áudio(s), {len(plan.visual_cues)} visual(is), {len(plan.text_overlays)} texto(s)\n\n"
            "Responda 'aprovar' (ou clique no botão abaixo) para renderizar em 4K e subir no Google Drive, "
            "ou envie novos ajustes por texto ou áudio!"
        )

        assert update.effective_message is not None
        with preview_path.open("rb") as video_file:
            await update.effective_message.reply_video(
                video=video_file,
                width=target_w,
                height=target_h,
                caption=caption[:1024],
                supports_streaming=True,
                reply_markup=self._approval_keyboard(),
            )

        if status_msg:
            try:
                await status_msg.delete()
            except BadRequest:
                pass

        return WAITING_APPROVAL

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

        target_w, target_h = compute_target_resolution(
            project.metadata,
            plan.framing.aspect_ratio,
            "final_4k",
        )
        sub_path = self.settings.temp_final_dir / f"{project.project_id}_4k.ass"
        built_sub = build_ass_subtitles(
            words=project.transcript.all_words(),
            segments=plan.segments,
            config=plan.subtitles,
            play_res_x=target_w,
            play_res_y=target_h,
            output_path=sub_path,
            text_overlays=plan.text_overlays,
            subtitle_replacements=plan.subtitle_replacements,
            intro_card=plan.intro_card,
            watermark_text=self.settings.watermark_text,
        )

        encoder_label = "NVENC (RTX)" if self.settings.use_nvenc else "libx264 (slow, CRF 18)"
        status_msg = await self._send_or_edit_status(
            update,
            f"🎬 Renderizando versão final em 4K ({target_w}x{target_h}, {encoder_label})...\n"
            "Isso pode levar alguns minutos dependendo da duração do vídeo.",
            status_msg,
        )

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        final_filename = f"editado_4k_{timestamp}_{project.project_id}.mp4"
        final_path = self.settings.temp_final_dir / final_filename

        async def _on_4k_progress(pct: int) -> None:
            nonlocal status_msg
            status_msg = await self._send_or_edit_status(
                update,
                f"🎬 Renderizando versão final em 4K ({target_w}x{target_h}, {encoder_label})... {pct}%",
                status_msg,
            )

        await render_video_async(
            input_video=Path(project.raw_video_path),
            output_video=final_path,
            meta=project.metadata,
            plan=plan,
            quality="final_4k",
            assets_manager=self.assets_manager,
            subtitle_path=built_sub,
            use_nvenc=self.settings.use_nvenc,
            progress_callback=_on_4k_progress,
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
                    f"🎉 *Vídeo final 4K pronto e salvo no Google Drive!*\n\n"
                    f"• Arquivo: `{final_filename}`\n"
                    f"• Resolução: {target_w}x{target_h} | Tamanho: {size_mb:.1f} MB\n"
                    f"• Link no Drive: {web_link}\n\n"
                    "🧹 Arquivos temporários locais limpos. Envie um novo vídeo quando quiser!",
                    status_msg,
                )
                self._cleanup_project(project.user_id, delete_final_file=final_path)
                return WAITING_VIDEO
            except Exception as exc:
                logger.exception("Falha ao subir vídeo 4K para o Google Drive")
                await self._send_or_edit_status(
                    update,
                    f"⚠️ Vídeo 4K renderizado ({size_mb:.1f} MB), mas falhou o upload para o Google Drive:\n{exc}\n\n"
                    f"📁 O arquivo foi preservado localmente em:\n`{final_path}`",
                    status_msg,
                )
                self._cleanup_project(project.user_id, delete_final_file=None)
                return WAITING_VIDEO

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

        conv_handler = ConversationHandler(
            entry_points=[
                CommandHandler("start", self._authorized_only(self.cmd_start)),
                MessageHandler(
                    (filters.VIDEO | filters.Document.VIDEO | filters.Regex(r"drive\.google\.com")),
                    self._authorized_only(self.handle_video_input),
                ),
            ],
            states={
                WAITING_VIDEO: [
                    MessageHandler(
                        (filters.VIDEO | filters.Document.VIDEO | (filters.TEXT & ~filters.COMMAND)),
                        self._authorized_only(self.handle_video_input),
                    ),
                ],
                WAITING_INSTRUCTIONS: [
                    CallbackQueryHandler(self._authorized_only(self.handle_preset_callback)),
                    MessageHandler(
                        ((filters.TEXT & ~filters.COMMAND) | filters.VOICE | filters.AUDIO),
                        self._authorized_only(self.handle_instructions),
                    ),
                ],
                WAITING_APPROVAL: [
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
