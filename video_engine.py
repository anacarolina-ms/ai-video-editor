"""Motor de edição de vídeo assíncrono em FFmpeg.

Suporta:
- Jump cuts com `trim`/`atrim` + `setpts`/`asetpts` + `concat` (sem dessincronia A/V)
  e variação de zoom sutil (105%-110%) por corte ou alternado automaticamente.
- Enquadramento 16:9, 9:16 (crop center/left/right) ou proporção original + zoom.
- Color grading Clean Lo-Fi (faded blacks + contraste médio orgânico) e grão analógico 35mm.
- Tratamento de voz (EQ quente nos graves/médios + compressor suave + loudnorm).
- Overlays de vídeo e imagens com posicionamento, opacidade e chroma key opcional.
- Mixagem de efeitos sonoros (SFX) e trilhas (BGM) com atraso, volume e fade.
- Queima de legendas e textos `.ass` (fontes customizadas via `fontsdir`, escape seguro no Windows).
- Prévia leve em 720p (`-preset ultrafast -crf 28`) e render final em 4K (`-crf 18 -preset slow` ou NVENC).
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
import wave
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Literal

import numpy as np

from assets_manager import AssetsManager
from models import AudioAssetCue, EditPlan, IntroCardConfig, VideoMetadata, VisualAssetCue
from subtitle_builder import compute_typewriter_schedule

logger = logging.getLogger(__name__)

_INTRO_BG_NAMES: dict[tuple[str, bool], str] = {
    ("terminal_dark", False): "intro_overlay_terminal_dark_16x9",
    ("terminal_light", False): "intro_overlay_terminal_light_16x9",
    ("rpg_cream", False): "intro_overlay_rpg_cream_16x9",
    ("rpg_night", False): "intro_overlay_rpg_night_16x9",
    ("terminal_dark", True): "intro_overlay_terminal_dark_9x16",
    ("terminal_light", True): "intro_overlay_terminal_light_9x16",
    ("rpg_cream", True): "intro_overlay_rpg_cream_9x16",
    ("rpg_night", True): "intro_overlay_rpg_night_9x16",
}


def generate_typewriter_wav(intro: IntroCardConfig, output_wav: Path) -> Path:
    """Sintetiza áudio stereo 48kHz com som tátil em cada caractere digitado na tela de abertura."""
    sr = 48000
    n_samples = int(sr * intro.duration)
    buf = np.zeros(n_samples, dtype=np.float32)
    rng = np.random.default_rng(abs(hash(intro.text)) % 100_000)

    schedule = compute_typewriter_schedule(intro.text, intro.duration)
    for ch_time, ch in schedule:
        if ch.isspace():
            continue
        idx = int(ch_time * sr)
        if intro.sound_style == "rpg_blip":
            dur = 0.038
            n = int(sr * dur)
            t = np.linspace(0, dur, n, endpoint=False)
            freq = float(rng.uniform(740.0, 860.0))
            phase = (t * freq) % 1.0
            sig = np.where(phase < 0.35, 1.0, -1.0) * np.exp(-t * 55.0) * 0.24
        else:  # keyboard mecânico tátil
            dur = 0.032
            n = int(sr * dur)
            t = np.linspace(0, dur, n, endpoint=False)
            click = rng.normal(0, 1, n) * np.exp(-t * 210.0) * 0.45
            thock = np.sin(2 * np.pi * float(rng.uniform(1100.0, 1900.0)) * t) * np.exp(-t * 140.0) * 0.20
            sig = click + thock

        end_i = min(n_samples, idx + len(sig))
        if idx < n_samples:
            buf[idx:end_i] += sig[: end_i - idx]

    stereo = np.column_stack([buf, buf])
    pcm = (np.clip(stereo, -0.95, 0.95) * 32767.0).astype(np.int16)
    output_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(output_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return output_wav


class FFmpegError(RuntimeError):
    """Erro legível encapsulando falhas de execução do FFmpeg/FFprobe."""


def escape_ffmpeg_filter_path(path: Path) -> str:
    """Escapa caminhos do Windows/POSIX para uso dentro de filtros FFmpeg (ex: `ass=`)."""
    posix = path.resolve().as_posix()
    return posix.replace("\\", "/").replace(":", r"\:").replace("'", r"\'")


def _ensure_even(value: int) -> int:
    return max(2, value - (value % 2))


def compute_target_resolution(
    meta: VideoMetadata,
    aspect_ratio: Literal["original", "16:9", "9:16"],
    quality: Literal["preview_720p", "final_4k"],
) -> tuple[int, int]:
    """Calcula a resolução (largura, altura) par ideal para 720p ou 4K."""
    if quality == "preview_720p":
        if aspect_ratio == "9:16":
            return (720, 1280)
        if aspect_ratio == "16:9":
            return (1280, 720)
        if meta.width >= meta.height:
            target_h = min(720, meta.height)
            target_w = int(round(target_h * (meta.width / max(1, meta.height))))
        else:
            target_w = min(720, meta.width)
            target_h = int(round(target_w * (meta.height / max(1, meta.width))))
        return (_ensure_even(target_w), _ensure_even(target_h))

    # final_4k
    if aspect_ratio == "9:16":
        return (2160, 3840)
    if aspect_ratio == "16:9":
        return (3840, 2160)

    if max(meta.width, meta.height) >= 3840:
        return (_ensure_even(meta.width), _ensure_even(meta.height))
    if meta.width >= meta.height:
        target_w = 3840
        target_h = int(round(target_w * (meta.height / max(1, meta.width))))
    else:
        target_h = 3840
        target_w = int(round(target_h * (meta.width / max(1, meta.height))))
    return (_ensure_even(target_w), _ensure_even(target_h))


def _build_crop_and_scale_filter(
    *,
    meta: VideoMetadata,
    target_w: int,
    target_h: int,
    aspect_ratio: Literal["original", "16:9", "9:16"],
    crop_mode: Literal["center", "left", "right"],
    zoom: float,
) -> str:
    filters: list[str] = []

    if aspect_ratio != "original":
        target_ar = target_w / target_h
        if crop_mode == "left":
            x_expr = "0"
        elif crop_mode == "right":
            x_expr = "iw-ow"
        else:
            x_expr = "(iw-ow)/2"
        crop_w = f"if(gt(iw/ih,{target_ar:.6f}),ih*{target_ar:.6f},iw)"
        crop_h = f"if(gt(iw/ih,{target_ar:.6f}),ih,iw/{target_ar:.6f})"
        filters.append(f"crop=w='{crop_w}':h='{crop_h}':x='{x_expr}':y='(ih-oh)/2'")

    if zoom > 1.01:
        z = min(max(zoom, 1.0), 1.8)
        filters.append(f"crop=w='iw/{z:.3f}':h='ih/{z:.3f}':x='(iw-ow)/2':y='(ih-oh)/2'")

    filters.append(f"scale={target_w}:{target_h}:flags=lanczos")
    filters.append("setsar=1")
    return ",".join(filters)


def _overlay_xy_expression(
    position: Literal[
        "fullscreen",
        "center",
        "top",
        "bottom",
        "above_video",
        "below_video",
        "pip_top_right",
        "pip_top_left",
        "pip_bottom_right",
        "pip_bottom_left",
        "side_left_upper",
        "side_right_upper",
        "side_left_lower",
        "side_right_lower",
    ],
    *,
    is_underline: bool = False,
) -> str:
    if position == "fullscreen":
        return "0:0"
    if position == "pip_top_right":
        return "W-w-36:48"
    if position == "pip_top_left":
        return "36:48"
    if position == "pip_bottom_right":
        return "W-w-36:H-h-140"
    if position == "pip_bottom_left":
        return "36:H-h-140"
    if position == "side_left_upper":
        return "28:H*0.19"
    if position == "side_right_upper":
        return "W-w-28:H*0.19"
    if position == "side_left_lower":
        return "28:H-h-H*0.17"
    if position == "side_right_lower":
        return "W-w-28:H-h-H*0.17"
    if position == "above_video":
        return "(W-w)/2:H*0.07"
    if position == "below_video":
        return "(W-w)/2:H-h-H*0.12"
    if position == "top":
        return "(W-w)/2:H*0.175" if is_underline else "(W-w)/2:H*0.08"
    if position == "bottom":
        return "(W-w)/2:H-h-H*0.10"
    return "(W-w)/2:(H-h)/2"


def build_ffmpeg_command(
    *,
    input_video: Path,
    output_video: Path,
    meta: VideoMetadata,
    plan: EditPlan,
    quality: Literal["preview_720p", "final_4k"],
    subtitle_path: Path | None = None,
    fonts_dir: Path | None = None,
    resolved_visuals: list[tuple[VisualAssetCue, Path]] | None = None,
    resolved_audios: list[tuple[AudioAssetCue, Path]] | None = None,
    intro_bg_path: Path | None = None,
    intro_audio_path: Path | None = None,
    use_nvenc: bool = False,
) -> list[str]:
    """Constrói o comando FFmpeg completo (função pura, fácil de testar)."""
    resolved_visuals = resolved_visuals or []
    resolved_audios = resolved_audios or []

    target_w, target_h = compute_target_resolution(meta, plan.framing.aspect_ratio, quality)
    has_intro = bool(
        plan.intro_card.enabled
        and plan.intro_card.text.strip()
        and intro_bg_path is not None
        and intro_audio_path is not None
    )
    intro_dur = plan.intro_card.duration if has_intro else 0.0
    total_timeline_duration = plan.edited_duration

    cmd: list[str] = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "warning", "-i", str(input_video)]

    visual_input_indices: list[tuple[int, VisualAssetCue, Path]] = []
    audio_input_indices: list[tuple[int, AudioAssetCue, Path]] = []
    next_idx = 1

    intro_v_idx: int | None = None
    intro_a_idx: int | None = None
    if has_intro and intro_bg_path is not None and intro_audio_path is not None:
        cmd.extend(["-loop", "1", "-t", f"{intro_dur:.3f}", "-i", str(intro_bg_path)])
        intro_v_idx = next_idx
        next_idx += 1
        cmd.extend(["-i", str(intro_audio_path)])
        intro_a_idx = next_idx
        next_idx += 1

    for cue, path in resolved_visuals:
        if cue.kind == "image":
            cmd.extend(["-loop", "1", "-t", f"{max(0.2, cue.end - cue.start):.3f}", "-i", str(path)])
        else:
            cmd.extend(["-stream_loop", "-1", "-i", str(path)])
        visual_input_indices.append((next_idx, cue, path))
        next_idx += 1

    for cue, path in resolved_audios:
        if cue.kind == "bgm":
            cmd.extend(["-stream_loop", "-1", "-i", str(path)])
        else:
            cmd.extend(["-i", str(path)])
        audio_input_indices.append((next_idx, cue, path))
        next_idx += 1

    filter_parts: list[str] = []

    # 1. Jump cuts + zoom alternado por corte (105%-110%) + concatenação sem dessincronia
    concat_inputs: list[str] = []
    for i, seg in enumerate(plan.segments):
        seg_zoom = seg.zoom
        if seg_zoom <= 1.005 and plan.framing.alternate_cut_zoom and (i % 2 == 1):
            seg_zoom = 1.07

        seg_v_chain = [f"trim=start={seg.start:.3f}:end={seg.end:.3f}", "setpts=PTS-STARTPTS"]
        if seg_zoom > 1.005:
            z = min(max(seg_zoom, 1.0), 1.25)
            seg_v_chain.append(f"crop=w='iw/{z:.3f}':h='ih/{z:.3f}':x='(iw-ow)/2':y='(ih-oh)/2'")
            seg_v_chain.append(f"scale={_ensure_even(meta.width)}:{_ensure_even(meta.height)}:flags=lanczos")
            seg_v_chain.append("setsar=1")

        filter_parts.append(f"[0:v]{','.join(seg_v_chain)}[vseg{i}]")
        concat_inputs.append(f"[vseg{i}]")
        if meta.has_audio:
            seg_dur = max(0.05, seg.end - seg.start)
            fade_expr = ""
            if len(plan.segments) > 1 and seg_dur > 0.08:
                fade_d = 0.018
                fade_out_st = max(0.0, seg_dur - fade_d)
                fade_expr = f",afade=t=in:st=0:d={fade_d:.3f},afade=t=out:st={fade_out_st:.3f}:d={fade_d:.3f}"
            filter_parts.append(
                f"[0:a]atrim=start={seg.start:.3f}:end={seg.end:.3f},asetpts=PTS-STARTPTS{fade_expr}[aseg{i}]"
            )
            concat_inputs.append(f"[aseg{i}]")

    n_segs = len(plan.segments)
    if meta.has_audio:
        filter_parts.append(f"{''.join(concat_inputs)}concat=n={n_segs}:v=1:a=1[vbase][abase]")
        current_a = "abase"
    else:
        filter_parts.append(f"{''.join(concat_inputs)}concat=n={n_segs}:v=1:a=0[vbase]")
        if audio_input_indices:
            filter_parts.append(
                f"anullsrc=channel_layout=stereo:sample_rate=48000,atrim=0:{plan.edited_duration:.3f}[abase]"
            )
            current_a = "abase"
        else:
            current_a = ""

    # 2. Enquadramento (crop + zoom global + scale)
    framing_chain = _build_crop_and_scale_filter(
        meta=meta,
        target_w=target_w,
        target_h=target_h,
        aspect_ratio=plan.framing.aspect_ratio,
        crop_mode=plan.framing.crop_mode,
        zoom=plan.framing.zoom,
    )
    filter_parts.append(f"[vbase]{framing_chain}[vframed]")
    current_v = "vframed"

    # 3. Color Grading Clean Lo-Fi (faded blacks + contraste médio) + Grão Analógico 35mm
    grade_filters: list[str] = []
    if plan.color_grade.preset == "clean_lofi":
        grade_filters.append("curves=all='0/0.05 0.25/0.26 0.75/0.76 1/0.97'")
        grade_filters.append("eq=contrast=1.04:saturation=0.94:brightness=0.01")
    if plan.color_grade.film_grain_35mm:
        grade_filters.append("noise=alls=4:allf=t+u")
    if grade_filters:
        filter_parts.append(f"[{current_v}]{','.join(grade_filters)}[vgrade]")
        current_v = "vgrade"

    # 3b. Tratamento de voz (EQ quente + compressor suave + loudnorm) no áudio principal
    if current_a and meta.has_audio:
        voice_filters: list[str] = []
        if plan.audio_polish.warm_voice_eq:
            voice_filters.extend(
                [
                    "highpass=f=75",
                    "equalizer=f=180:width_type=o:width=1.5:g=2.2",
                    "equalizer=f=3200:width_type=o:width=1.5:g=1.2",
                ]
            )
        if plan.audio_polish.smooth_compressor:
            voice_filters.extend(
                [
                    "acompressor=threshold=-18dB:ratio=2.5:attack=15:release=180:makeup=2",
                    "loudnorm=I=-16:TP=-1.5:LRA=9",
                ]
            )
        if voice_filters:
            filter_parts.append(f"[{current_a}]{','.join(voice_filters)}[avoice]")
            current_a = "avoice"

    # 3c. Overlay transparente da janela de intro sobre o início do vídeo (t=0 -> intro_dur)
    if has_intro and intro_v_idx is not None:
        filter_parts.append(
            f"[{intro_v_idx}:v]scale={target_w}:{target_h},format=rgba,"
            f"trim=0:{intro_dur:.3f},setpts=PTS-STARTPTS[vintro_ov]"
        )
        filter_parts.append(
            f"[{current_v}][vintro_ov]overlay=0:0:enable='between(t,0,{intro_dur:.3f})':eof_action=pass[vwithintro]"
        )
        current_v = "vwithintro"

    # 4. Overlays, Telas Timeskip e Doodles/Stickers PNG
    for idx, (in_idx, cue, asset_path) in enumerate(visual_input_indices):
        v_chain: list[str] = []
        if cue.position == "fullscreen":
            v_chain.append(f"scale={target_w}:{target_h}:force_original_aspect_ratio=increase,crop={target_w}:{target_h}")
        else:
            ov_w = _ensure_even(int(target_w * cue.scale_ratio))
            v_chain.append(f"scale={ov_w}:-2")

        v_chain.append("format=rgba")
        if cue.chroma_key:
            v_chain.append(f"colorkey={cue.chroma_key}:0.25:0.10")
        if cue.opacity < 0.99:
            v_chain.append(f"colorchannelmixer=aa={cue.opacity:.2f}")

        dur = max(0.2, cue.end - cue.start)
        v_chain.append(f"trim=0:{dur:.3f},setpts=PTS-STARTPTS+{cue.start:.3f}/TB")

        ov_label = f"ov{idx}"
        out_label = f"vov{idx}"
        filter_parts.append(f"[{in_idx}:v]{','.join(v_chain)}[{ov_label}]")

        xy = _overlay_xy_expression(cue.position, is_underline="underline" in asset_path.stem.lower())
        filter_parts.append(
            f"[{current_v}][{ov_label}]overlay={xy}:enable='between(t,{cue.start:.3f},{cue.end:.3f})':eof_action=pass[{out_label}]"
        )
        current_v = out_label

    # 5. Queima de legendas, digitação do intro e assinatura opcional (.ass)
    if subtitle_path is not None:
        escaped_sub = escape_ffmpeg_filter_path(subtitle_path)
        sub_filter = f"ass='{escaped_sub}'"
        if fonts_dir is not None and fonts_dir.exists():
            sub_filter += f":fontsdir='{escape_ffmpeg_filter_path(fonts_dir)}'"
        filter_parts.append(f"[{current_v}]{sub_filter}[vsub]")
        current_v = "vsub"

    # 6. Mixagem de áudio (som de digitação do intro + SFX + BGM)
    has_extra_audio = bool(audio_input_indices or (has_intro and intro_a_idx is not None))
    if has_extra_audio and current_a:
        mix_labels = [f"[{current_a}]"]
        if has_intro and intro_a_idx is not None:
            filter_parts.append(
                f"[{intro_a_idx}:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,"
                f"atrim=0:{intro_dur:.3f},asetpts=PTS-STARTPTS,volume=-10.0dB[aintro_mix]"
            )
            mix_labels.append("[aintro_mix]")

        for idx, (in_idx, cue, _) in enumerate(audio_input_indices):
            a_chain: list[str] = ["aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo"]
            if cue.kind == "bgm":
                clip_dur = max(0.1, total_timeline_duration - cue.start)
                a_chain.append(f"atrim=0:{clip_dur:.3f},asetpts=PTS-STARTPTS")
            elif cue.end is not None:
                clip_dur = max(0.1, cue.end - cue.start)
                a_chain.append(f"atrim=0:{clip_dur:.3f},asetpts=PTS-STARTPTS")

            if cue.fade_in > 0.0:
                a_chain.append(f"afade=t=in:st=0:d={cue.fade_in:.2f}")
            if cue.fade_out > 0.0 and (cue.end is not None or cue.kind == "bgm"):
                total_d = (total_timeline_duration - cue.start) if cue.kind == "bgm" else (cue.end - cue.start)
                fade_st = max(0.0, total_d - cue.fade_out)
                a_chain.append(f"afade=t=out:st={fade_st:.2f}:d={cue.fade_out:.2f}")

            a_chain.append(f"volume={cue.volume_db:.1f}dB")
            delay_ms = int(round(cue.start * 1000))
            if delay_ms > 0:
                a_chain.append(f"adelay={delay_ms}|{delay_ms}")

            a_label = f"acue{idx}"
            filter_parts.append(f"[{in_idx}:a]{','.join(a_chain)}[{a_label}]")
            mix_labels.append(f"[{a_label}]")

        filter_parts.append(
            f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:dropout_transition=2:normalize=0[amix]"
        )
        current_a = "amix"

    cmd.extend(["-filter_complex", ";".join(filter_parts)])
    cmd.extend(["-map", f"[{current_v}]"])
    if current_a:
        cmd.extend(["-map", f"[{current_a}]"])

    # 8. Codec e presets de qualidade
    if quality == "preview_720p":
        cmd.extend(["-c:v", "libx264", "-preset", "ultrafast", "-crf", "28", "-pix_fmt", "yuv420p"])
        if current_a:
            cmd.extend(["-c:a", "aac", "-b:a", "128k"])
    else:
        if use_nvenc:
            cmd.extend(["-c:v", "h264_nvenc", "-preset", "p6", "-cq", "18", "-rc", "vbr", "-pix_fmt", "yuv420p"])
        else:
            cmd.extend(["-c:v", "libx264", "-preset", "slow", "-crf", "18", "-pix_fmt", "yuv420p"])
        if current_a:
            cmd.extend(["-c:a", "aac", "-b:a", "192k"])

    cmd.extend(["-progress", "pipe:1", "-nostats", "-movflags", "+faststart", str(output_video)])
    return cmd


async def probe_video_async(video_path: Path) -> VideoMetadata:
    """Extrai resolução, duração, FPS e presença de áudio via ffprobe assíncrono."""
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(video_path),
    ]
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await proc.communicate()
    if proc.returncode != 0:
        raise FFmpegError(f"Erro no ffprobe ao inspecionar vídeo: {stderr.decode('utf-8', errors='replace')}")

    data = json.loads(stdout.decode("utf-8"))
    streams = data.get("streams", [])
    video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not video_stream:
        raise FFmpegError("Arquivo enviado não contém faixa de vídeo válida.")

    has_audio = any(s.get("codec_type") == "audio" for s in streams)
    width = int(video_stream.get("width", 1920))
    height = int(video_stream.get("height", 1080))

    tags = video_stream.get("tags") or {}
    rotate = int(tags.get("rotate", 0) or 0)
    if abs(rotate) in (90, 270):
        width, height = height, width

    duration = float(data.get("format", {}).get("duration") or video_stream.get("duration") or 0.0)

    fps = 30.0
    fps_raw = video_stream.get("avg_frame_rate") or video_stream.get("r_frame_rate") or "30/1"
    if "/" in fps_raw:
        num, den = fps_raw.split("/", 1)
        if float(den) > 0:
            fps = float(num) / float(den)

    return VideoMetadata(
        width=width,
        height=height,
        duration=round(duration, 3),
        fps=round(fps, 2),
        has_audio=has_audio,
    )


async def render_video_async(
    *,
    input_video: Path,
    output_video: Path,
    meta: VideoMetadata,
    plan: EditPlan,
    quality: Literal["preview_720p", "final_4k"],
    assets_manager: AssetsManager,
    subtitle_path: Path | None = None,
    use_nvenc: bool = False,
    progress_callback: Callable[[int], Awaitable[None]] | None = None,
) -> Path:
    """Executa a renderização FFmpeg de forma assíncrona com progresso em tempo real (0-100%)."""
    output_video.parent.mkdir(parents=True, exist_ok=True)

    resolved_visuals: list[tuple[VisualAssetCue, Path]] = []
    for cue in plan.visual_cues:
        asset_path = assets_manager.resolve_asset_path(cue.asset_id)
        if asset_path:
            resolved_visuals.append((cue, asset_path))

    resolved_audios: list[tuple[AudioAssetCue, Path]] = []
    for cue in plan.audio_cues:
        asset_path = assets_manager.resolve_asset_path(cue.asset_id)
        if asset_path:
            resolved_audios.append((cue, asset_path))

    intro_bg_path: Path | None = None
    intro_audio_path: Path | None = None
    if plan.intro_card.enabled and plan.intro_card.text.strip():
        target_w, target_h = compute_target_resolution(meta, plan.framing.aspect_ratio, quality)
        is_vert = target_h > target_w
        bg_name = _INTRO_BG_NAMES.get((plan.intro_card.style, is_vert), "timeskip_terminal_dev_dark_16x9")
        intro_bg_path = assets_manager.resolve_asset_path(bg_name)
        if intro_bg_path:
            intro_audio_path = output_video.parent / f"intro_typing_{uuid.uuid4().hex[:8]}.wav"
            generate_typewriter_wav(plan.intro_card, intro_audio_path)

    cmd = build_ffmpeg_command(
        input_video=input_video,
        output_video=output_video,
        meta=meta,
        plan=plan,
        quality=quality,
        subtitle_path=subtitle_path,
        fonts_dir=assets_manager.get_fonts_dir(),
        resolved_visuals=resolved_visuals,
        resolved_audios=resolved_audios,
        intro_bg_path=intro_bg_path,
        intro_audio_path=intro_audio_path,
        use_nvenc=use_nvenc,
    )

    logger.info("Executando FFmpeg (%s): %s", quality, output_video.name)
    logger.debug("=== COMANDO FFMPEG ===\n%s\n=== FIM DO COMANDO ===", " ".join(cmd))
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )

        total_us = max(1.0, plan.edited_duration * 1_000_000.0)
        last_logged_pct = -1
        last_cb_pct = -1

        async def _read_progress() -> None:
            nonlocal last_logged_pct, last_cb_pct
            assert proc.stdout is not None
            step = 5 if logger.isEnabledFor(logging.DEBUG) else 10
            while True:
                raw_line = await proc.stdout.readline()
                if not raw_line:
                    break
                line = raw_line.decode("utf-8", errors="replace").strip()
                pct: int | None = None
                if line.startswith("out_time_us="):
                    val = line.split("=", 1)[1].strip()
                    if val.isdigit():
                        pct = min(99, int((int(val) / total_us) * 100))
                elif line == "progress=end":
                    pct = 100

                if pct is not None:
                    if pct == 100 or pct >= last_logged_pct + step:
                        last_logged_pct = pct
                        logger.info("Progresso FFmpeg (%s): %d%%", quality, pct)
                    if progress_callback and (pct == 100 or pct >= last_cb_pct + 15):
                        last_cb_pct = pct
                        try:
                            await progress_callback(pct)
                        except Exception:
                            pass

        async def _read_stderr() -> bytes:
            assert proc.stderr is not None
            return await proc.stderr.read()

        _, stderr = await asyncio.gather(_read_progress(), _read_stderr())
        await proc.wait()
    finally:
        if intro_audio_path is not None:
            intro_audio_path.unlink(missing_ok=True)

    if proc.returncode != 0:
        err_text = stderr.decode("utf-8", errors="replace").strip()
        if quality == "final_4k" and use_nvenc and ("nvenc" in err_text.lower() or "cuda" in err_text.lower()):
            logger.warning("NVENC indisponível nesta build do FFmpeg; refazendo render 4K com libx264...")
            return await render_video_async(
                input_video=input_video,
                output_video=output_video,
                meta=meta,
                plan=plan,
                quality=quality,
                assets_manager=assets_manager,
                subtitle_path=subtitle_path,
                use_nvenc=False,
                progress_callback=progress_callback,
            )
        tail = "\n".join(err_text.splitlines()[-20:])
        raise FFmpegError(f"FFmpeg falhou (código {proc.returncode}):\n{tail}")

    if not output_video.exists() or output_video.stat().st_size == 0:
        raise FFmpegError("FFmpeg concluiu sem gerar um arquivo de vídeo válido.")

    return output_video
