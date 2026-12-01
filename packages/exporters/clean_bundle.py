"""CleanBundleExporter — exportação universal (MP4 cortado limpo + .srt + stems de áudio).

Ideal para assumir a edição manualmente no CapCut, Premiere ou DaVinci em qualquer etapa
sem overlays ou legendas queimadas no vídeo.
"""

from __future__ import annotations

import asyncio
import json
import logging
import shutil
from pathlib import Path

from assets_manager import AssetsManager
from config import Settings
from exporters.base import BaseExporter, ExportRequest, ExportResult, build_srt_content

logger = logging.getLogger(__name__)


def _build_clean_cut_ffmpeg_command(
    request: ExportRequest,
    output_mp4: Path,
) -> list[str]:
    """Monta comando FFmpeg somente com cortes (`segments`), enquadramento (`framing`) e polimento de voz."""
    plan = request.plan
    meta = request.metadata
    if plan.framing.aspect_ratio == "9:16":
        out_w, out_h = 1080, 1920
    elif plan.framing.aspect_ratio == "16:9":
        out_w, out_h = 1920, 1080
    else:
        out_w, out_h = meta.width, meta.height
    out_w = max(2, out_w - (out_w % 2))
    out_h = max(2, out_h - (out_h % 2))

    filters: list[str] = []
    concat_v: list[str] = []
    concat_a: list[str] = []

    for idx, seg in enumerate(plan.segments):
        filters.append(f"[0:v]trim=start={seg.start:.3f}:end={seg.end:.3f},setpts=PTS-STARTPTS[v{idx}]")
        concat_v.append(f"[v{idx}]")
        if meta.has_audio:
            filters.append(f"[0:a]atrim=start={seg.start:.3f}:end={seg.end:.3f},asetpts=PTS-STARTPTS[a{idx}]")
            concat_a.append(f"[a{idx}]")

    n = len(plan.segments)
    if n == 1:
        v_chain = "[v0]"
        a_chain = "[a0]" if meta.has_audio else ""
    else:
        if meta.has_audio:
            interleaved = "".join(f"{concat_v[i]}{concat_a[i]}" for i in range(n))
            filters.append(f"{interleaved}concat=n={n}:v=1:a=1[vcat][acat]")
            v_chain, a_chain = "[vcat]", "[acat]"
        else:
            filters.append(f"{''.join(concat_v)}concat=n={n}:v=1:a=0[vcat]")
            v_chain, a_chain = "[vcat]", ""

    # Enquadramento limpo sem overlays
    if plan.framing.aspect_ratio != "original":
        crop_x = "(iw-ow)/2"
        if plan.framing.crop_mode == "left":
            crop_x = "0"
        elif plan.framing.crop_mode == "right":
            crop_x = "iw-ow"
        filters.append(
            f"{v_chain}scale={out_w}:{out_h}:force_original_aspect_ratio=increase,"
            f"crop={out_w}:{out_h}:{crop_x}:(ih-oh)/2,setsar=1[vout]"
        )
    else:
        filters.append(f"{v_chain}setsar=1[vout]")

    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(request.raw_video_path),
    ]

    if meta.has_audio:
        a_filters: list[str] = []
        if request.include_voice_polish and plan.audio_polish.warm_voice_eq:
            a_filters.append("equalizer=f=180:width_type=o:width=1.2:g=2.5,highpass=f=75")
        if request.include_voice_polish and plan.audio_polish.smooth_compressor:
            a_filters.append("acompressor=threshold=-18dB:ratio=3:attack=10:release=120,loudnorm=I=-16:TP=-1.5:LRA=11")
        if a_filters:
            filters.append(f"{a_chain}{','.join(a_filters)}[aout]")
            a_out = "[aout]"
        else:
            a_out = a_chain
        cmd.extend(["-filter_complex", ";".join(filters), "-map", "[vout]", "-map", a_out])
    else:
        cmd.extend(["-filter_complex", ";".join(filters), "-map", "[vout]", "-an"])

    cmd.extend(
        [
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-movflags",
            "+faststart",
            str(output_mp4),
        ]
    )
    return cmd


class CleanBundleExporter(BaseExporter):
    """Exporta pacote universal limpo: MP4 cortado + .srt + stems de SFX/BGM + manifesto JSON."""

    target = "clean_bundle"
    label_pt = "Pacote Limpo (MP4 + .srt + Áudios)"

    def __init__(self, settings: Settings, assets_manager: AssetsManager) -> None:
        self.settings = settings
        self.assets_manager = assets_manager

    async def export(self, request: ExportRequest) -> ExportResult:
        bundle_name = request.project_name or f"{request.project_id}_clean_bundle"
        bundle_dir = request.output_dir / bundle_name
        bundle_dir.mkdir(parents=True, exist_ok=True)

        warnings: list[str] = []
        artifacts: dict[str, str] = {}

        # 1. Vídeo cortado limpo (sem legendas/overlays queimados)
        clean_mp4 = bundle_dir / "clean_cut.mp4"
        cmd = _build_clean_cut_ffmpeg_command(request, clean_mp4)
        logger.info("CleanBundleExporter: gerando %s", clean_mp4)
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _, stderr = await proc.communicate()
        if proc.returncode != 0:
            err_tail = stderr.decode("utf-8", errors="ignore")[-400:]
            raise RuntimeError(f"CleanBundleExporter falhou no FFmpeg: {err_tail}")
        artifacts["clean_video"] = str(clean_mp4)

        # 2. Legendas .srt sincronizadas
        srt_content = build_srt_content(request.transcript, request.plan)
        if srt_content:
            srt_path = bundle_dir / "subtitles.srt"
            srt_path.write_text(srt_content, encoding="utf-8")
            artifacts["subtitles_srt"] = str(srt_path)
        else:
            warnings.append("Transcrição sem palavras; arquivo .srt não foi gerado.")

        # 3. Stems de SFX/BGM referenciados no plano
        stems_dir = bundle_dir / "stems"
        audio_manifest: list[dict[str, object]] = []
        for idx, cue in enumerate(request.plan.audio_cues, start=1):
            asset = self.assets_manager.get_asset(cue.asset_id)
            if asset is None:
                warnings.append(f"Asset de áudio não encontrado no catálogo: {cue.asset_id}")
                continue
            src_path = Path(asset.local_path)
            if not src_path.is_file():
                warnings.append(f"Arquivo de áudio ausente em disco: {src_path}")
                continue
            stems_dir.mkdir(parents=True, exist_ok=True)
            dest_name = f"{idx:02d}_{cue.kind}_{src_path.name}"
            dest_path = stems_dir / dest_name
            shutil.copy2(src_path, dest_path)
            audio_manifest.append(
                {
                    "file": f"stems/{dest_name}",
                    "kind": cue.kind,
                    "start": cue.start,
                    "end": cue.end,
                    "volume_db": cue.volume_db,
                    "fade_in": cue.fade_in,
                    "fade_out": cue.fade_out,
                    "name": asset.name,
                }
            )

        manifest_path = bundle_dir / "audio_cues_manifest.json"
        manifest_path.write_text(json.dumps(audio_manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        artifacts["audio_manifest"] = str(manifest_path)

        plan_path = bundle_dir / "edit_plan.json"
        plan_path.write_text(request.plan.model_dump_json(indent=2), encoding="utf-8")
        artifacts["edit_plan"] = str(plan_path)

        instructions = (
            f"Pacote limpo gerado em `{bundle_dir}`.\n"
            "Arraste `clean_cut.mp4` + `subtitles.srt` (e os arquivos de `stems/`, se houver) "
            "direto para o CapCut, Premiere ou DaVinci Resolve para finalizar manualmente."
        )
        return ExportResult(
            target="clean_bundle",
            output_dir=bundle_dir,
            primary_path=clean_mp4,
            artifacts=artifacts,
            instructions_pt=instructions,
            warnings=warnings,
        )
