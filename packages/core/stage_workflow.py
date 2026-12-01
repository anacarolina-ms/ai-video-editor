"""Orquestração de edição em etapas (Staged Workflow) e gerador de proxy 540p para o Web Studio.

Mantém `EditPlan` como fonte única de verdade: cada etapa modifica apenas o seu subconjunto
de campos e preserva as decisões já aprovadas em etapas anteriores.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from models import EditPlan, SubtitleConfig

logger = logging.getLogger(__name__)

EditStage = Literal["full", "rough_cut", "subtitles", "pacing_audio", "visual_polish"]


@dataclass(frozen=True)
class StageSpec:
    """Metadados e escopo de campos de uma etapa do pipeline."""

    id: EditStage
    title_pt: str
    description_pt: str
    default_instruction: str
    owned_fields: tuple[str, ...]
    prompt_directive: str


STAGE_SPECS: dict[EditStage, StageSpec] = {
    "full": StageSpec(
        id="full",
        title_pt="Edição Completa",
        description_pt="Gera ou ajusta todo o EditPlan de uma vez (cortes, legendas, áudio e visual).",
        default_instruction="Faça a edição completa do vídeo mantendo bom ritmo, voz tratada e legendas claras.",
        owned_fields=(),
        prompt_directive="",
    ),
    "rough_cut": StageSpec(
        id="rough_cut",
        title_pt="Etapa 1 — Roteiro & Cortes",
        description_pt="Define apenas cortes secos (segments), enquadramento (framing) e polimento de voz.",
        default_instruction=(
            "Faça o rough cut focado em storytelling: remova pausas longas, erros de gravação, "
            "hesitações e trechos repetidos mantendo a narrativa fluida, com tratamento de voz limpo."
        ),
        owned_fields=("segments", "audio_polish", "framing"),
        prompt_directive=(
            "MODO ETAPA 1 (ROTEIRO & ROUGH CUT): foque EXCLUSIVAMENTE em `segments` (cortes, ritmo narrativo "
            "e remoção de pausas/erros), `framing` e `audio_polish`. "
            "NÃO crie overlays visuais, motion_cues, retro_windows, media_grids nem SFX nesta etapa."
        ),
    ),
    "subtitles": StageSpec(
        id="subtitles",
        title_pt="Etapa 2 — Legendas & Ortografia",
        description_pt="Ajusta apenas estilo de legendas, correções ortográficas e overrides por trecho.",
        default_instruction=(
            "Configure as legendas dinâmicas com destaque na palavra falada e corrija erros "
            "ortográficos ou fonéticos da transcrição."
        ),
        owned_fields=("subtitles", "subtitle_replacements", "subtitle_overrides"),
        prompt_directive=(
            "MODO ETAPA 2 (LEGENDAS & ORTOGRAFIA): foque EXCLUSIVAMENTE em `subtitles`, "
            "`subtitle_replacements` e `subtitle_overrides`. "
            "Preserve integralmente os cortes (`segments`), áudio e elementos visuais existentes."
        ),
    ),
    "pacing_audio": StageSpec(
        id="pacing_audio",
        title_pt="Etapa 3 — Ritmo, Câmera & Áudio",
        description_pt="Adiciona movimentos de câmera (snap_zoom/slow_push_in), SFX e trilha BGM.",
        default_instruction=(
            "Adicione dinamismo de câmera (snap_zoom em momentos de ênfase, slow_push_in em explicações) "
            "e trilha/SFX sutis do catálogo sem poluir a fala."
        ),
        owned_fields=("camera_cues", "audio_cues"),
        prompt_directive=(
            "MODO ETAPA 3 (RITMO, CÂMERA & ÁUDIO): foque EXCLUSIVAMENTE em `camera_cues` e `audio_cues` "
            "(SFX pontuais e/ou BGM do catálogo). NÃO altere cortes (`segments`) nem legendas existentes."
        ),
    ),
    "visual_polish": StageSpec(
        id="visual_polish",
        title_pt="Etapa 4 — Visual, Motion & Cor",
        description_pt="Adiciona textos em tela, motion graphics, overlays/PiP, janelas retrô, card e cor.",
        default_instruction=(
            "Adicione polimento visual equilibrado: textos de apoio/hook, motion graphics ou overlays "
            "relevantes do catálogo e color grading limpo."
        ),
        owned_fields=(
            "text_overlays",
            "motion_cues",
            "visual_cues",
            "media_grids",
            "framed_card",
            "framed_card_overrides",
            "intro_card",
            "color_grade",
        ),
        prompt_directive=(
            "MODO ETAPA 4 (VISUAL, MOTION & COR): foque em `text_overlays`, `motion_cues`, "
            "`visual_cues`, `media_grids`, `framed_card`, `framed_card_overrides`, `intro_card` e `color_grade`. "
            "Você TAMBÉM pode incluir SFX sincronizados (ex: `mouse-click` em `audio_cues` com `kind='sfx'`) "
            "para acompanhar novos memes/overlays — eles serão mesclados sem apagar a BGM nem os SFX já aprovados. "
            "NÃO altere cortes (`segments`) nem legendas já aprovadas."
        ),
    ),
}


def get_stage_spec(stage: str) -> StageSpec:
    """Retorna a especificação de uma etapa válida ou levanta ValueError."""
    if stage not in STAGE_SPECS:
        valid = ", ".join(STAGE_SPECS.keys())
        raise ValueError(f"Etapa inválida '{stage}'. Use uma de: {valid}")
    return STAGE_SPECS[stage]  # type: ignore[index]


def list_stage_specs() -> list[dict[str, object]]:
    """Lista serializável das etapas para API/UI/Bot."""
    return [
        {
            "id": spec.id,
            "title_pt": spec.title_pt,
            "description_pt": spec.description_pt,
            "default_instruction": spec.default_instruction,
            "owned_fields": list(spec.owned_fields),
        }
        for spec in STAGE_SPECS.values()
    ]


def build_stage_prompt_directive(stage: EditStage) -> str:
    """Retorna a diretiva de escopo para anexar ao prompt do AI Director."""
    return get_stage_spec(stage).prompt_directive


def merge_stage_plan(
    base_plan: EditPlan | None,
    generated_plan: EditPlan,
    stage: EditStage,
) -> EditPlan:
    """Aplica apenas os campos pertencentes à `stage` sobre `base_plan`.

    - Em `stage == "full"`, retorna `generated_plan` integralmente.
    - Se `base_plan` ainda não existir e `stage == "rough_cut"`, cria uma base limpa
      com legendas desativadas e sem overlays para permitir exportação imediata do rough cut.
    - Para qualquer outra etapa com `base_plan` existente, preserva intactos todos os campos
      fora do escopo da etapa.
    """
    spec = get_stage_spec(stage)
    if stage == "full":
        return generated_plan

    if base_plan is None:
        anchor = EditPlan(
            summary_pt=generated_plan.summary_pt,
            segments=generated_plan.segments,
            subtitles=SubtitleConfig(enabled=False, style="none"),
        )
    else:
        anchor = base_plan

    updates: dict[str, object] = {"summary_pt": generated_plan.summary_pt}
    for field_name in spec.owned_fields:
        updates[field_name] = getattr(generated_plan, field_name)

    # Na Etapa 4 (visual_polish), mescla novos SFX (ex: mouse-click de memes/overlays)
    # preservando BGM e SFX já aprovados na Etapa 3, sem empilhar dois SFX no mesmo instante (±0.25s).
    if stage == "visual_polish" and base_plan is not None:
        merged_audio = list(anchor.audio_cues)
        for cue in generated_plan.audio_cues:
            if cue.kind != "sfx":
                continue
            has_nearby_sfx = any(
                existing.kind == "sfx" and abs(existing.start - cue.start) < 0.25
                for existing in merged_audio
            )
            if not has_nearby_sfx:
                merged_audio.append(cue)
        updates["audio_cues"] = merged_audio

    return anchor.model_copy(update=updates)


async def generate_proxy_540p_async(
    raw_video_path: Path,
    output_path: Path,
    *,
    max_short_side: int = 540,
    crf: int = 26,
) -> Path:
    """Gera um proxy H.264 leve (540p, GOP curto) para scrubbing instantâneo no Web Studio.

    Não modifica o vídeo bruto original e reutiliza o proxy se já existir em disco.
    """
    if output_path.is_file() and output_path.stat().st_size > 0:
        return output_path

    if not raw_video_path.is_file():
        raise FileNotFoundError(f"Vídeo bruto não encontrado para proxy: {raw_video_path}")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_output = output_path.with_suffix(".tmp.mp4")

    # Mantém a proporção original garantindo dimensões pares (exigência H.264 yuv420p)
    scale_filter = (
        f"scale='if(gte(iw,ih),-2,min({max_short_side},iw))':"
        f"'if(gte(iw,ih),min({max_short_side},ih),-2)'"
    )

    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(raw_video_path),
        "-vf",
        scale_filter,
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        str(crf),
        "-pix_fmt",
        "yuv420p",
        "-g",
        "15",
        "-keyint_min",
        "15",
        "-sc_threshold",
        "0",
        "-c:a",
        "aac",
        "-b:a",
        "96k",
        "-movflags",
        "+faststart",
        str(tmp_output),
    ]

    logger.info("Gerando proxy 540p para Web Studio: %s -> %s", raw_video_path.name, output_path.name)
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    _, stderr = await proc.communicate()
    if proc.returncode != 0:
        if tmp_output.exists():
            tmp_output.unlink(missing_ok=True)
        err_tail = stderr.decode("utf-8", errors="ignore")[-400:]
        raise RuntimeError(f"Falha ao gerar proxy 540p via FFmpeg: {err_tail}")

    tmp_output.replace(output_path)
    return output_path
