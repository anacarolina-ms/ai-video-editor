"""Diretor de Edição por IA usando o SDK oficial `google-genai` (Gemini 2.5 Flash).

Cruza a transcrição com timestamps + catálogo de insumos + pedido do usuário
(ou pedido de ajuste iterativo) e retorna um `EditPlan` determinístico via Structured Outputs.
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

from google import genai
from google.genai import types
from pydantic import BaseModel

from assets_manager import AssetsManager
from config import Settings
from core.audio_cut_refiner import is_hesitation_word
from models import EditPlan, Transcript, VideoMetadata

logger = logging.getLogger(__name__)

_UNSUPPORTED_SCHEMA_KEYS = {"default", "exclusiveMinimum", "exclusiveMaximum"}
_STABLE_FLASH_RE = re.compile(r"^(?:models/)?gemini-(\d+)\.(\d+)-flash$")
_PREVIEW_FLASH_RE = re.compile(r"^(?:models/)?gemini-(\d+)\.(\d+)-flash(?:-[a-z0-9-]+)?$")
_EXCLUDED_FLASH_KEYWORDS = ("lite", "tts", "image", "audio", "exp", "thinking", "8b")


def rank_flash_models(model_names: list[str]) -> list[str]:
    """Ordena modelos `gemini-X.Y-flash` do mais recente ao mais antigo (estáveis -> alias -> preview -> lite)."""
    stable: list[tuple[tuple[int, int], str]] = []
    preview: list[tuple[tuple[int, int], str]] = []
    lite: list[tuple[tuple[int, int], str]] = []
    aliases: list[str] = []

    for raw in model_names:
        short = raw.removeprefix("models/")
        lower = short.lower()
        if short == "gemini-2.5-flash" or any(bad in lower for bad in ("tts", "image", "audio", "live", "exp", "thinking", "8b")):
            continue
        if short == "gemini-flash-latest":
            aliases.append(short)
            continue
        if "lite" in lower:
            m_l = _PREVIEW_FLASH_RE.match(short)
            if m_l:
                lite.append(((int(m_l.group(1)), int(m_l.group(2))), short))
            continue
        m_stable = _STABLE_FLASH_RE.match(short)
        if m_stable:
            stable.append(((int(m_stable.group(1)), int(m_stable.group(2))), short))
            continue
        m_prev = _PREVIEW_FLASH_RE.match(short)
        if m_prev:
            preview.append(((int(m_prev.group(1)), int(m_prev.group(2))), short))

    stable.sort(key=lambda x: x[0], reverse=True)
    preview.sort(key=lambda x: x[0], reverse=True)
    lite.sort(key=lambda x: x[0], reverse=True)

    ordered: list[str] = []
    for name in [n for _, n in stable] + aliases + [n for _, n in preview] + [n for _, n in lite]:
        if name not in ordered:
            ordered.append(name)
    return ordered


def pick_latest_flash_model(model_names: list[str]) -> str | None:
    """Seleciona o modelo `gemini-X.Y-flash` mais recente (preferindo estáveis sobre preview)."""
    ranked = rank_flash_models(model_names)
    return ranked[0] if ranked else None


def _strip_defaults_from_schema(node: Any) -> Any:
    """Remove chaves não suportadas e força campos de configuração como required para o Gemini não omiti-los."""
    if isinstance(node, dict):
        cleaned = {k: _strip_defaults_from_schema(v) for k, v in node.items() if k not in _UNSUPPORTED_SCHEMA_KEYS}
        if cleaned.get("type") == "object" and isinstance(cleaned.get("properties"), dict):
            # Garante que o Gemini preencha explicitamente color_grade, audio_polish, framing, audio_cues, etc.
            if cleaned.get("title") in {"EditPlan", "FramingConfig", "ColorGradeConfig", "AudioPolishConfig", "SubtitleConfig", "IntroCardConfig"}:
                cleaned["required"] = list(cleaned["properties"].keys())
        return cleaned
    if isinstance(node, list):
        return [_strip_defaults_from_schema(item) for item in node]
    return node


def build_gemini_response_schema(model_cls: type[BaseModel]) -> dict[str, Any]:
    """Gera JSON Schema compatível com `google-genai` a partir de um modelo Pydantic."""
    return _strip_defaults_from_schema(model_cls.model_json_schema())

SYSTEM_INSTRUCTION = """
Você é um Diretor de Edição de Vídeo Profissional especializado em YouTube (16:9), Reels e TikTok (9:16),
com forte domínio de estética minimalista moderna + nostalgia retrô (90/2000, pixel art, RPG 16-bit, terminal dev) + clean lo-fi.
Sua tarefa é gerar um plano de edição JSON determinístico (EditPlan) que será executado diretamente pelo FFmpeg.

REGRAS CRÍTICAS:
1. `segments` define os intervalos [start, end] do VÍDEO ORIGINAL (em segundos) que serão MANTIDOS na edição.
   - Os intervalos devem estar em ordem crescente, sem sobreposição e dentro de [0, duração_total].
   - Para "Jump Cut" / remover pausas/silêncios/hesitações: corte lacunas marcadas como `[SILÊNCIO: ...]`, `[PAUSA: ...]` (> 0.5s) e remova trechos marcados como `[HESITAÇÃO: ...]` ("ééé", "ããã", "hum") e erros de fala/repetições evidentes na transcrição, deixando ~0.08s a 0.12s de respiro natural nas bordas das falas (nunca corte no meio de uma palavra).
   - Cada segmento pode ter `zoom` individual (ex: 1.05 a 1.15) e `camera_motion`:
     * `"snap_zoom"`: alternância brusca estilo viral entre `scale(1)` e `scale(1.15)` com curva bezier rápida no corte (ideal para punchlines, reações e jump cuts enérgicos).
     * `"slow_push_in"`: zoom contínuo suave (`scale: 1.0 -> 1.05`) durante falas envolventes, storytelling e tomadas de setup.
     * `"none"`: câmera estática (ou use `framing.alternate_cut_zoom=true` para alternar 100%/107% automaticamente entre cortes).
   - Se o usuário NÃO pedir cortes, mantenha o vídeo inteiro em um único segmento [0, duração_total] e use `camera_cues` para aplicar `snap_zoom` ou `slow_push_in` em momentos específicos da timeline!
2. `subtitles`:
   - `minimal_bottom`: 16:9 YouTube — Sentence case, pequena e discreta no terço inferior, branca com sombra suave (~35%) usando `Inter` ou `Montserrat`.
   - `reels_yellow` / `reels_white`: 9:16 Shorts/Reels — bold centralizada no terço inferior, 3 a 5 palavras por frame (`Montserrat`).
   - `accent_color` (para legendas e `text_overlays`): priorize a paleta principal do canal:
     * `blue` (#4CC9F0 — LED RGB azul),
     * `pink` (#FF6EC7 — LED RGB rosa),
     * `orange` (#FF9F43 — lâmpada solarizada / âmbar),
     * `purple` (#B388FF — roxo neon suave),
     * `white` (#FFFFFF).
     (Evite usar `yellow` como cor principal, a menos que o usuário peça amarelo explicitamente.)
   - `subtitles.outline`: deixe `false` (cor sólida limpa sem contorno preto), a menos que o usuário peça contorno preto.
   - `none` (com enabled=false): sem legendas.
3. `text_overlays`:
   - Fontes disponíveis em `01_Fontes`: `'Press Start 2P'`, `'VT323'`, `'Caveat'`, `'Patrick Hand'`, `'Playfair Display'`, `'JetBrains Mono'`, `'Montserrat'`, `'Inter'`.
   - Sempre preencha `font_name` com o nome exato da fonte pedida pelo usuário (ex: `'Press Start 2P'` ou `'VT323'` para retrô/pixel, `'Caveat'` para manuscrito, `'Playfair Display'` para ironia).
   - Se o usuário pedir "sem contorno preto" ou "cor sólida", defina `outline=false`.
   - Use `position` (`top`, `top_left`, `top_right`, `center`, `bottom`) evitando sobrepor legendas no rodapé (prefira `top`, `top_left` ou `top_right`).
   - Para doodles desenhados à mão (`doodle_arrow_curved`, `doodle_circle_highlight`, `doodle_underline`, `doodle_sparkles`), stickers pixel art animados (`sticker_pixel_heart`, `sticker_pixel_coffee`, `sticker_pixel_star`) e telas de timeskip animadas (`timeskip_terminal`, `timeskip_rpg`), use **`motion_cues`** (gráficos vetoriais animados nativos do Remotion — não dependem de PNG).
   - Para destacar palavras ou frases de impacto faladas no vídeo (ex: termos técnicos, conquistas, palavras-chave), use `kind="impact_word"` em fonte grande (`'VT323'`, `'Press Start 2P'` ou `'Montserrat'`), `outline=false`, cor sólida da paleta (`blue`, `pink`, `orange`, `purple` ou `white`), sincronizado no instante exato em que a palavra é falada, E adicione um SFX curto (`sfx_8bit_menu_blip`, `sfx_8bit_gameboy_confirm`, `sfx_8bit_coin_chime` ou clique de teclado/mouse) em `audio_cues` no MESMO `start` timestamp!
   - Em rodadas de ajuste, NÃO remova `visual_cues`, `motion_cues`, `camera_cues`, `retro_windows` ou `audio_cues` do plano anterior a menos que o usuário peça explicitamente para removê-los.
   - `intro_card`: para vídeos em formato **YouTube 16:9**, ative `intro_card.enabled=true` com um título/resumo curto de 3 a 7 palavras sem `>` no início (ex: `"engenharia mecatrônica & docência"`), escolhendo `style` (`terminal_dark`, `terminal_light`, `rpg_cream` ou `rpg_night`) e `sound_style` (`keyboard` para terminal ou `rpg_blip` para RPG). Para Shorts 9:16, deixe `intro_card.enabled=false` (a menos que o usuário peça).
4. `color_grade` e `audio_polish`:
   - Quando o usuário pedir estética *clean lo-fi*, *faded blacks* ou *grão 35mm*, ative `color_grade.preset="clean_lofi"` e/ou `color_grade.film_grain_35mm=true`.
   - Quando pedir tratamento de voz / voz quente / volume linear, ative `audio_polish.warm_voice_eq=true` e `audio_polish.smooth_compressor=true`.
5. `framing`:
   - `original`, `16:9` (YouTube) ou `9:16` (Reels/TikTok com `crop_mode`: `center`, `left` ou `right`).
6. Insumos (`audio_cues`, `visual_cues`, `camera_cues` e `retro_windows` — efeitos virais reutilizáveis):
   - Use APENAS `asset_id` que existam literalmente no CATÁLOGO DE INSUMOS fornecido. Nunca invente IDs.
   - **SINCRONIZAÇÃO EXATA COM A FALA (`anchor_text` OBRIGATÓRIO)**:
     * Para **todo** `visual_cues` (PiP/memes), `text_overlays` (`impact_word`), `retro_windows` e `camera_cues` que deva entrar em um momento específico da fala, SEMPRE preencha `anchor_text` com **1 a 4 palavras consecutivas EXATAS** da transcrição falada naquele instante (ex: `anchor_text="deu um erro"` ou `anchor_text="mecatrônica"`). O motor usa esse `anchor_text` para travar a entrada no milissegundo exato da legenda colorida (e sincronizar o SFX pareado)!
   - **Overlays Flutuantes (Picture-in-Picture & Memes)** via `visual_cues`:
     * Reserve `visual_cues` para **memes (PNG/GIF), GIFs de reação, prints e B-roll** do catálogo, escolhendo pelo nome descritivo que faça sentido humorístico ou narrativo com o que está sendo falado.
     * Use `position` nos cantos Picture-in-Picture (`pip_top_right`, `pip_top_left`, `pip_bottom_right`, `pip_bottom_left`) ou `center`/`top` com `border_style="white_rounded"`, `animate_pop=true` e `anchor_text` preenchido para entrar exatamente na palavra falada com pop suave (`spring` 0 -> 1), cantos arredondados e borda branca nítida (evite cobrir legendas no rodapé central).
   - **Snap Zoom & Slow Push-in** via `camera_cues` (e/ou `segments[].camera_motion`):
     * Use `camera_cues` com `kind="snap_zoom"` (`target_scale=1.15`) em palavras-chave, piadas ou quebras de ritmo para dar dinamismo sem precisar cortar o áudio.
     * Use `camera_cues` com `kind="slow_push_in"` (`target_scale=1.05`) em trechos de explicação contínua, storytelling ou tomadas de setup.
   - **Janelas Retrô (OS / CLI)** via `retro_windows`:
     * Use para comentários irônicos, alertas técnicos, avisos de erro engraçados, dicas rápidas ou contexto estilo OS retrô sem depender de PNG externo!
     * Escolha `style="win95"` (caixa de diálogo Windows 95/98), `style="macos_classic"` (janela clássica macOS com listras na barra de título) ou `style="retro_cli"` (terminal retrô).
     * Preencha `title` curto (ex: `"erro_critico.exe"`, `"System Alert"`, `"bash — dev"`) e `text` conciso (digitado frame a frame), escolhendo `icon` (`info`, `warning`, `error`, `terminal`, `none`) e `position` (`top_right`, `top_left`, `top`, `center`, `bottom_left`, `bottom_right`).
   - Os timestamps (`start`, `end`) de `audio_cues`, `visual_cues`, `motion_cues`, `camera_cues`, `retro_windows` e `text_overlays` são relativos à TIMELINE PÓS-CORTE.
   - Para BGM Lo-Fi por baixo da voz, use `volume_db` entre -24 e -19 (`fade_in=1.0`, `fade_out=1.5`).
   - Para SFX 8-bit/foley pontuais, use `volume_db` entre -12 e -5.
   - Se o catálogo estiver vazio, deixe `audio_cues=[]` e `visual_cues=[]` (mas você ainda pode usar `camera_cues`, `retro_windows`, `motion_cues` e `text_overlays` livremente!).
7. `subtitle_replacements` (REVISÃO ORTOGRÁFICA OBRIGATÓRIA):
   - Leia toda a transcrição procurando erros fonéticos típicos do Whisper em português ou inglês técnico (ex: "megatrônica" -> "mecatrônica", "gradação" -> "graduação", "donato" -> "dom nato", "no ensalado de aula" -> "em sala de aula", "paiton" -> "Python", nomes de cidades/empresas/linguagens).
   - Liste cada correção em `subtitle_replacements` (`wrong` exatamente como aparece na transcrição, `correct` com ortografia impecável).
8. Em rodadas de AJUSTE ITERATIVO:
   - Preserve todas as decisões do `PLANO ATUAL` que o usuário não pediu para alterar e modifique apenas o que foi solicitado.
9. Escreva `summary_pt` em português claro e conciso resumindo o que será feito.
""".strip()


def _format_transcript_for_prompt(transcript: Transcript) -> str:
    """Formata a transcrição com timestamps, silêncios, pausas intra-frase e hesitações vocais detectadas."""
    if not transcript.segments:
        return "(Nenhuma fala detectada no áudio.)"

    lines: list[str] = []
    prev_end = 0.0
    for seg in transcript.segments:
        gap = seg.start - prev_end
        if gap >= 0.5:
            lines.append(f"[SILÊNCIO: {prev_end:.2f}s -> {seg.start:.2f}s ({gap:.2f}s)]")

        # Se houver timestamps palavra-a-palavra, expõe pausas internas (>=0.35s) e hesitações ("ééé", "hum")
        if seg.words:
            chunk_words: list[str] = []
            chunk_start: float | None = None
            chunk_end: float = seg.start

            def _flush_chunk() -> None:
                nonlocal chunk_words, chunk_start
                if chunk_words and chunk_start is not None:
                    lines.append(f"[{chunk_start:.2f}s -> {chunk_end:.2f}s] {' '.join(chunk_words)}")
                chunk_words = []
                chunk_start = None

            for w_idx, w in enumerate(seg.words):
                prev_w = seg.words[w_idx - 1] if w_idx > 0 else None
                next_w = seg.words[w_idx + 1] if w_idx + 1 < len(seg.words) else None

                if prev_w is not None:
                    inner_gap = w.start - prev_w.end
                    if inner_gap >= 0.35:
                        _flush_chunk()
                        lines.append(f"[PAUSA: {prev_w.end:.2f}s -> {w.start:.2f}s ({inner_gap:.2f}s)]")

                if is_hesitation_word(w, prev_w, next_w):
                    _flush_chunk()
                    lines.append(
                        f"[HESITAÇÃO: {w.start:.2f}s -> {w.end:.2f}s ({w.end - w.start:.2f}s) \"{w.word.strip()}\"]"
                    )
                    continue

                if chunk_start is None:
                    chunk_start = w.start
                chunk_words.append(w.word.strip())
                chunk_end = w.end

            _flush_chunk()
        else:
            lines.append(f"[{seg.start:.2f}s -> {seg.end:.2f}s] {seg.text}")

        prev_end = seg.end

    tail_gap = transcript.duration - prev_end
    if tail_gap >= 0.5:
        lines.append(f"[SILÊNCIO FINAL: {prev_end:.2f}s -> {transcript.duration:.2f}s ({tail_gap:.2f}s)]")
    return "\n".join(lines)


class AIDirector:
    """Gera e refina planos de edição usando o Gemini Flash mais recente com Structured Outputs."""

    def __init__(self, settings: Settings, assets_manager: AssetsManager) -> None:
        self.settings = settings
        self.assets_manager = assets_manager
        # Timeout de 25s por tentativa para falhar rápido e acionar o próximo modelo Flash
        self._client = genai.Client(
            api_key=settings.gemini_api_key,
            http_options=types.HttpOptions(timeout=25_000),
        )
        self._candidate_models: list[str] = []

    def resolve_candidate_models(self, *, force_refresh: bool = False) -> list[str]:
        """Retorna lista ordenada de modelos Flash candidatos (do mais novo ao fallback)."""
        if self._candidate_models and not force_refresh:
            return list(self._candidate_models)

        discovered: list[str] = []
        try:
            available: list[str] = []
            for m in self._client.models.list():
                name = getattr(m, "name", None) or ""
                actions = getattr(m, "supported_actions", None) or []
                if name and (not actions or "generateContent" in actions):
                    available.append(name)
            discovered = rank_flash_models(available)
        except Exception as exc:
            logger.warning("Falha ao listar modelos Gemini (%s); usando lista padrão.", exc)

        if not discovered:
            discovered = ["gemini-3.8-flash", "gemini-3.7-flash", "gemini-3.6-flash", "gemini-3.5-flash", "gemini-flash-latest"]

        configured = self.settings.gemini_model.strip()
        if configured and configured.lower() != "auto":
            ordered = [configured] + [m for m in discovered if m != configured]
        else:
            ordered = discovered

        self._candidate_models = ordered
        logger.info("Cascata de modelos Gemini Flash: %s", ", ".join(ordered[:8]))
        return list(ordered)

    def _call_gemini(self, model_name: str, prompt: str) -> Any:
        config_kwargs: dict[str, Any] = {
            "system_instruction": SYSTEM_INSTRUCTION,
            "response_mime_type": "application/json",
            "response_schema": build_gemini_response_schema(EditPlan),
            "temperature": 0.2,
        }
        # Limita thinking_budget para respostas JSON rápidas (evita espera de minutos)
        if hasattr(types, "ThinkingConfig"):
            config_kwargs["thinking_config"] = types.ThinkingConfig(thinking_budget=1024)

        return self._client.models.generate_content(
            model=model_name,
            contents=prompt,
            config=types.GenerateContentConfig(**config_kwargs),
        )

    def create_edit_plan(
        self,
        *,
        transcript: Transcript,
        metadata: VideoMetadata,
        user_instruction: str,
        previous_plan: EditPlan | None = None,
        instruction_history: list[str] | None = None,
    ) -> EditPlan:
        """Gera um `EditPlan` novo ou ajusta o plano anterior conforme pedido do usuário."""
        transcript_block = _format_transcript_for_prompt(transcript)
        catalog_block = self.assets_manager.get_prompt_catalog(query=user_instruction)

        sections = [
            "## METADADOS DO VÍDEO ORIGINAL",
            f"- Resolução: {metadata.width}x{metadata.height}",
            f"- Duração total: {metadata.duration:.2f}s",
            f"- FPS: {metadata.fps:.2f}",
            f"- Possui áudio: {'Sim' if metadata.has_audio else 'Não'}",
            "",
            "## TRANSCRIÇÃO COM TIMESTAMPS (TIMELINE ORIGINAL)",
            transcript_block,
            "",
            "## CATÁLOGO DE INSUMOS DISPONÍVEIS (USE APENAS ESTES IDs)",
            catalog_block,
        ]

        if previous_plan is not None:
            sections.extend(
                [
                    "",
                    "## PLANO ATUAL (ANTES DESTE AJUSTE)",
                    previous_plan.model_dump_json(indent=2),
                ]
            )

        if instruction_history:
            history_str = "\n".join(f"{i}. {item}" for i, item in enumerate(instruction_history, start=1))
            sections.extend(["", "## HISTÓRICO DE INSTRUÇÕES ANTERIORES", history_str])

        sections.extend(
            [
                "",
                "## PEDIDO ATUAL DO USUÁRIO",
                user_instruction.strip(),
            ]
        )

        prompt = "\n".join(sections)
        candidates = self.resolve_candidate_models()[:8]
        logger.debug("=== PROMPT ENVIADO AO AI DIRECTOR ===\n%s\n=== FIM DO PROMPT ===", prompt)

        response: Any = None
        last_exc: Exception | None = None
        for model_name in candidates:
            logger.info("Consultando Gemini (%s) para gerar plano de edição...", model_name)
            try:
                response = self._call_gemini(model_name, prompt)
                logger.info("Plano recebido com sucesso de %s!", model_name)
                break
            except Exception as exc:
                last_exc = exc
                err_str = str(exc)
                if any(code in err_str for code in ("503", "504", "429", "404", "UNAVAILABLE", "DEADLINE_EXCEEDED", "NOT_FOUND")):
                    logger.warning("Modelo %s indisponível/lento (%s); tentando próximo da cascata...", model_name, err_str[:120])
                    continue
                raise

        if response is None:
            raise RuntimeError(f"Todos os modelos Gemini Flash falharam. Último erro: {last_exc}")

        raw_text = (response.text or "").strip()
        logger.debug("=== RESPOSTA JSON DO AI DIRECTOR ===\n%s\n=== FIM DA RESPOSTA ===", raw_text)
        if not raw_text:
            raise RuntimeError("Gemini retornou uma resposta vazia para o plano de edição.")
        plan = EditPlan.model_validate_json(raw_text)

        # Normaliza asset_id caso o Gemini tenha retornado o nome do arquivo em vez do hash id
        normalized_audio = []
        for cue in plan.audio_cues:
            cid = self.assets_manager.resolve_asset_id(cue.asset_id)
            if cid:
                normalized_audio.append(cue.model_copy(update={"asset_id": cid}))
        normalized_visual = []
        for cue in plan.visual_cues:
            cid = self.assets_manager.resolve_asset_id(cue.asset_id)
            if cid:
                normalized_visual.append(cue.model_copy(update={"asset_id": cid}))
        plan = plan.model_copy(update={"audio_cues": normalized_audio, "visual_cues": normalized_visual})

        sanitized = plan.sanitized(
            video_duration=metadata.duration,
            valid_asset_ids=self.assets_manager.valid_asset_ids(),
        )
        logger.debug("=== EDIT PLAN SANITIZADO ===\n%s\n=== FIM DO EDIT PLAN ===", sanitized.model_dump_json(indent=2))
        return sanitized

    async def create_edit_plan_async(
        self,
        *,
        transcript: Transcript,
        metadata: VideoMetadata,
        user_instruction: str,
        previous_plan: EditPlan | None = None,
        instruction_history: list[str] | None = None,
    ) -> EditPlan:
        return await asyncio.to_thread(
            self.create_edit_plan,
            transcript=transcript,
            metadata=metadata,
            user_instruction=user_instruction,
            previous_plan=previous_plan,
            instruction_history=instruction_history,
        )
