"""Gera, baixa e sobe um Kit de Identidade Visual e Sonora genérico para o Google Drive.

Subpastas criadas no Drive dentro da pasta definida em `BRAND_KIT_NAME` (padrão: `Brand_Kit_Assets`):
- 01_Fontes (Google Fonts OFL estáticas: Inter, Montserrat, Caveat, Patrick Hand, Playfair Display Italic, JetBrains Mono, Press Start 2P, VT323)
- 02_Telas_Timeskip_16x9 (RPG 16-bit + Terminal Retrô + versões PNG transparentes de intro)
- 03_Telas_Timeskip_9x16 (RPG 16-bit + Terminal Retrô + versões PNG transparentes de intro)
- 04_Doodles_Stickers_PNG (Doodles manuscritos + stickers pixel art PNG transparentes)
- 05_SFX_8bit_Analogico (SFX 8-bit chiptune, câmera analógica, mouse, tape hiss, digitação)
- 06_BGM_Lofi (Trilhas Lo-Fi CC0 do Internet Archive + loops Lo-Fi originais livres de direitos)

Uso:
  python build_brand_kit.py --generate   # gera assets locais (offline)
  python build_brand_kit.py --download   # baixa Google Fonts estáticas + Lo-Fi CC0
  python build_brand_kit.py --upload     # sobe tudo organizado no Drive e atualiza catalog.json
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from assets_manager import AssetsManager
from config import BASE_DIR, load_settings
from drive_client import GoogleDriveClient

_SETTINGS = load_settings(require_secrets=False)
KIT_ROOT_NAME = _SETTINGS.brand_kit_name
TERMINAL_HANDLE = _SETTINGS.brand_terminal_handle
LOCAL_KIT_DIR = BASE_DIR / "assets" / "drive" / KIT_ROOT_NAME

GOOGLE_FONTS_CSS: dict[str, str] = {
    "Inter-Regular.ttf": "Inter:wght@400",
    "Montserrat-Medium.ttf": "Montserrat:wght@500",
    "Montserrat-Bold.ttf": "Montserrat:wght@700",
    "Caveat-Bold.ttf": "Caveat:wght@700",
    "PatrickHand-Regular.ttf": "Patrick+Hand:wght@400",
    "PlayfairDisplay-Italic.ttf": "Playfair+Display:ital,wght@1,400",
    "JetBrainsMono-Medium.ttf": "JetBrains+Mono:wght@500",
    "PressStart2P-Regular.ttf": "Press+Start+2P:wght@400",
    "VT323-Regular.ttf": "VT323:wght@400",
}


# ---------------------------------------------------------------------------
# 1. Utilitários de áudio (WAV -> MP3 via FFmpeg)
# ---------------------------------------------------------------------------

def _find_ffmpeg() -> str | None:
    found = shutil.which("ffmpeg")
    if found:
        return found
    local_app = os.environ.get("LOCALAPPDATA", "")
    if local_app:
        winget_dir = Path(local_app) / "Microsoft" / "WinGet" / "Packages"
        if winget_dir.exists():
            for match in winget_dir.glob("Gyan.FFmpeg*/**/ffmpeg.exe"):
                return str(match)
    return None


def _save_stereo_mp3(samples: np.ndarray, mp3_path: Path, sample_rate: int = 44100) -> None:
    mp3_path.parent.mkdir(parents=True, exist_ok=True)
    wav_path = mp3_path.with_suffix(".wav")
    clipped = np.clip(samples, -0.98, 0.98)
    pcm = (clipped * 32767.0).astype(np.int16)
    channels = 1 if pcm.ndim == 1 else pcm.shape[1]

    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())

    ffmpeg_bin = _find_ffmpeg()
    if not ffmpeg_bin:
        return  # Mantém o .wav caso ffmpeg não esteja acessível neste shell

    try:
        subprocess.run(
            [ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error", "-i", str(wav_path), "-b:a", "192k", str(mp3_path)],
            check=True,
        )
    finally:
        wav_path.unlink(missing_ok=True)


def _square_tone(freq: float, dur: float, sr: int = 44100, amp: float = 0.35, duty: float = 0.5) -> np.ndarray:
    t = np.linspace(0, dur, int(sr * dur), endpoint=False)
    phase = (t * freq) % 1.0
    wave_sig = np.where(phase < duty, 1.0, -1.0)
    # Envelope suave para evitar estalos
    env = np.ones_like(t)
    attack = min(int(sr * 0.005), len(t) // 4)
    release = min(int(sr * 0.04), len(t) // 2)
    if attack > 0:
        env[:attack] = np.linspace(0, 1, attack)
    if release > 0:
        env[-release:] = np.linspace(1, 0, release)
    return wave_sig * env * amp


def _triangle_tone(freq: float, dur: float, sr: int = 44100, amp: float = 0.35) -> np.ndarray:
    t = np.linspace(0, dur, int(sr * dur), endpoint=False)
    sig = 2.0 * np.abs(2.0 * ((t * freq) % 1.0) - 1.0) - 1.0
    env = np.exp(-t * 4.5)
    return sig * env * amp


def generate_sfx_pack(out_dir: Path) -> list[Path]:
    """Sintetiza SFX 8-bit originais (livres de direitos) e foley analógico."""
    sr = 44100
    created: list[Path] = []
    rng = np.random.default_rng(42)

    # 1. Coin chime 8-bit (B5 -> E6)
    coin = np.concatenate([_square_tone(987.77, 0.085, sr, 0.32, 0.25), _square_tone(1318.51, 0.28, sr, 0.30, 0.25)])
    p = out_dir / "sfx_8bit_coin_chime.mp3"
    _save_stereo_mp3(coin, p, sr)
    created.append(p)

    # 2. Game Boy menu confirm (C6 -> G6)
    confirm = np.concatenate([_square_tone(1046.5, 0.055, sr, 0.28, 0.5), _square_tone(1567.98, 0.14, sr, 0.28, 0.5)])
    p = out_dir / "sfx_8bit_gameboy_confirm.mp3"
    _save_stereo_mp3(confirm, p, sr)
    created.append(p)

    # 3. Game Boy cursor blip
    blip = _square_tone(880.0, 0.045, sr, 0.26, 0.25)
    p = out_dir / "sfx_8bit_menu_blip.mp3"
    _save_stereo_mp3(blip, p, sr)
    created.append(p)

    # 4. HP Restored / Cozy Heal arpeggio (C5-E5-G5-B5-C6)
    notes = [523.25, 659.25, 783.99, 987.77, 1046.50]
    heal = np.concatenate([_triangle_tone(f, 0.11 if i < 4 else 0.38, sr, 0.42) for i, f in enumerate(notes)])
    p = out_dir / "sfx_8bit_hp_restored.mp3"
    _save_stereo_mp3(heal, p, sr)
    created.append(p)

    # 5. Level Up / Notification chime
    lvl_notes = [587.33, 739.99, 880.0, 1174.66]
    lvl = np.concatenate([_square_tone(f, 0.075 if i < 3 else 0.26, sr, 0.26, 0.35) for i, f in enumerate(lvl_notes)])
    p = out_dir / "sfx_8bit_level_up.mp3"
    _save_stereo_mp3(lvl, p, sr)
    created.append(p)

    # 6. Analog Camera Shutter Click
    t_sh = np.linspace(0, 0.22, int(sr * 0.22), endpoint=False)
    click1 = rng.normal(0, 1, len(t_sh)) * np.exp(-t_sh * 95.0) * 0.7
    delay_idx = int(sr * 0.055)
    click2 = np.zeros_like(t_sh)
    click2[delay_idx:] = rng.normal(0, 1, len(t_sh) - delay_idx) * np.exp(-(t_sh[: len(t_sh) - delay_idx]) * 70.0) * 0.55
    body = np.sin(2 * np.pi * 180 * t_sh) * np.exp(-t_sh * 40.0) * 0.25
    shutter = click1 + click2 + body
    p = out_dir / "sfx_analog_camera_shutter.mp3"
    _save_stereo_mp3(shutter, p, sr)
    created.append(p)

    # 7. Retro Mouse Click
    t_mc = np.linspace(0, 0.06, int(sr * 0.06), endpoint=False)
    mouse = (
        rng.normal(0, 1, len(t_mc)) * np.exp(-t_mc * 260.0) * 0.65
        + np.sin(2 * np.pi * 2100 * t_mc) * np.exp(-t_mc * 180.0) * 0.25
    )
    p = out_dir / "sfx_retro_mouse_click.mp3"
    _save_stereo_mp3(mouse, p, sr)
    created.append(p)

    # 8. Typewriter / Terminal Typing Burst (1.6s para timeskips)
    dur_ty = 1.6
    ty = np.zeros(int(sr * dur_ty), dtype=np.float32)
    pos = 0.05
    while pos < dur_ty - 0.12:
        idx = int(pos * sr)
        n = int(sr * 0.03)
        tt = np.linspace(0, 0.03, n, endpoint=False)
        key = (rng.normal(0, 1, n) * np.exp(-tt * 220.0) * 0.55) + (
            np.sin(2 * np.pi * rng.uniform(1200, 2400) * tt) * np.exp(-tt * 150.0) * 0.18
        )
        ty[idx : idx + n] += key
        pos += float(rng.uniform(0.065, 0.145))
    p = out_dir / "sfx_terminal_typing_burst.mp3"
    _save_stereo_mp3(ty, p, sr)
    created.append(p)

    # 9. Analog Tape Hiss & Vinyl Crackle Loop (12s)
    dur_hiss = 12.0
    n_hiss = int(sr * dur_hiss)
    white = rng.normal(0, 1, n_hiss)
    # Filtro passa-baixa simples (média móvel) para som quente de fita
    kernel = np.ones(14) / 14.0
    hiss = np.convolve(white, kernel, mode="same") * 0.09
    # Estalos sutis de vinil
    crackle_idx = rng.integers(0, n_hiss - 40, size=65)
    for ci in crackle_idx:
        hiss[ci : ci + 12] += rng.normal(0, 0.18, 12) * np.exp(-np.linspace(0, 5, 12))
    p = out_dir / "sfx_analog_tape_hiss_loop.mp3"
    _save_stereo_mp3(hiss, p, sr)
    created.append(p)

    return created


def generate_lofi_bgm_loops(out_dir: Path) -> list[Path]:
    """Sintetiza 2 loops Lo-Fi Chillhop originais (Rhodes quente + batida suave + tape hiss)."""
    sr = 44100
    rng = np.random.default_rng(77)
    created: list[Path] = []

    def _rhodes_chord(freqs: list[float], dur: float) -> np.ndarray:
        t = np.linspace(0, dur, int(sr * dur), endpoint=False)
        sig = np.zeros_like(t)
        for f in freqs:
            # Som quente de Rhodes (fundamental + 2º harmônico suave + leve tremolo)
            env = np.minimum(1.0, t / 0.03) * np.exp(-t * 0.85)
            tone = (
                0.70 * np.sin(2 * np.pi * f * t)
                + 0.22 * np.sin(2 * np.pi * (2 * f) * t) * np.exp(-t * 2.0)
                + 0.08 * np.sin(2 * np.pi * (3 * f) * t) * np.exp(-t * 3.5)
            )
            sig += tone * env
        trem = 0.92 + 0.08 * np.sin(2 * np.pi * 3.2 * t)
        return (sig / max(1, len(freqs))) * trem * 0.42

    def _build_track(chords: list[list[float]], bpm: float, repeats: int) -> np.ndarray:
        beat = 60.0 / bpm
        bar = beat * 4.0
        parts = [_rhodes_chord(c, bar) for _ in range(repeats) for c in chords]
        track = np.concatenate(parts)
        total_len = len(track)

        # Bumbo suave (lo-fi thump) e snare abafado
        kick_len = int(sr * 0.14)
        tk = np.linspace(0, 0.14, kick_len, endpoint=False)
        kick = np.sin(2 * np.pi * (115 * np.exp(-tk * 18) + 42) * tk) * np.exp(-tk * 22) * 0.32

        snare_len = int(sr * 0.09)
        ts = np.linspace(0, 0.09, snare_len, endpoint=False)
        snare = np.convolve(rng.normal(0, 1, snare_len), np.ones(10) / 10.0, mode="same") * np.exp(-ts * 34) * 0.18

        step = int(sr * beat)
        for b_idx in range(int(total_len / step)):
            pos = b_idx * step
            beat_in_bar = b_idx % 4
            if beat_in_bar in (0, 2) and pos + kick_len < total_len:
                track[pos : pos + kick_len] += kick
            if beat_in_bar in (1, 3) and pos + snare_len < total_len:
                track[pos : pos + snare_len] += snare

        # Tape hiss suave
        hiss = np.convolve(rng.normal(0, 1, total_len), np.ones(18) / 18.0, mode="same") * 0.03
        track += hiss
        # Fade in / out suaves
        fade = int(sr * 1.2)
        track[:fade] *= np.linspace(0, 1, fade)
        track[-fade:] *= np.linspace(1, 0, fade)
        return np.column_stack([track, track])

    # Track 1: Rainy Code Lo-Fi (Fmaj7 -> Em7 -> Dm7 -> Cmaj7)
    chords_1 = [
        [174.61, 220.00, 261.63, 329.63],
        [164.81, 196.00, 246.94, 293.66],
        [146.83, 174.61, 220.00, 261.63],
        [130.81, 164.81, 196.00, 246.94],
    ]
    p1 = out_dir / "bgm_lofi_rainy_code_original.mp3"
    _save_stereo_mp3(_build_track(chords_1, bpm=76.0, repeats=3), p1, sr)
    created.append(p1)

    # Track 2: Midnight Desk Cozy (Kalimba/Marimba acústica vibe Animal Crossing, 94 BPM, sem boom-bap)
    def _kalimba_note(freq: float, dur: float, amp: float = 0.34) -> np.ndarray:
        t = np.linspace(0, dur, int(sr * dur), endpoint=False)
        env = np.minimum(1.0, t / 0.008) * np.exp(-t * 4.2)
        pluck = (
            0.78 * np.sin(2 * np.pi * freq * t)
            + 0.16 * np.sin(2 * np.pi * (2.0 * freq) * t) * np.exp(-t * 9.0)
            + 0.06 * np.sin(2 * np.pi * (3.98 * freq) * t) * np.exp(-t * 16.0)
        )
        return pluck * env * amp

    beat2 = 60.0 / 94.0
    total_dur2 = beat2 * 32.0  # 8 compassos (~20.4s)
    track2 = np.zeros(int(sr * total_dur2), dtype=np.float32)

    # Melodia pentatônica suave em Dó maior / Lá menor (estilo jogo cozy)
    melody = [
        (0.0, 523.25), (0.5, 659.25), (1.0, 783.99), (2.0, 659.25), (3.0, 587.33),
        (4.0, 440.00), (4.5, 523.25), (5.0, 659.25), (6.5, 587.33), (7.0, 523.25),
        (8.0, 349.23), (8.5, 440.00), (9.0, 523.25), (10.0, 659.25), (11.0, 587.33),
        (12.0, 392.00), (12.5, 493.88), (13.0, 587.33), (14.5, 659.25), (15.0, 523.25),
    ]
    bass_prog = [(0.0, 130.81), (4.0, 110.00), (8.0, 174.61), (12.0, 196.00)]

    for rep in (0.0, 16.0):
        for b_pos, freq in melody:
            idx = int((b_pos + rep) * beat2 * sr)
            note = _kalimba_note(freq, beat2 * 1.4, amp=0.34)
            end_i = min(len(track2), idx + len(note))
            track2[idx:end_i] += note[: end_i - idx]
        for b_pos, freq in bass_prog:
            idx = int((b_pos + rep) * beat2 * sr)
            dur_b = beat2 * 3.8
            tb = np.linspace(0, dur_b, int(sr * dur_b), endpoint=False)
            bass = np.sin(2 * np.pi * freq * tb) * np.minimum(1.0, tb / 0.04) * np.exp(-tb * 0.9) * 0.24
            end_i = min(len(track2), idx + len(bass))
            track2[idx:end_i] += bass[: end_i - idx]

    # Sutil textura de fita quente
    hiss2 = np.convolve(rng.normal(0, 1, len(track2)), np.ones(22) / 22.0, mode="same") * 0.018
    track2 += hiss2
    fade2 = int(sr * 1.0)
    track2[:fade2] *= np.linspace(0, 1, fade2)
    track2[-fade2:] *= np.linspace(1, 0, fade2)

    p2 = out_dir / "bgm_lofi_midnight_desk_original.mp3"
    _save_stereo_mp3(np.column_stack([track2, track2]), p2, sr)
    created.append(p2)

    return created


# ---------------------------------------------------------------------------
# 2. Geradores Visuais (Telas Timeskip 16:9 / 9:16 + Doodles + Pixel Stickers)
# ---------------------------------------------------------------------------

def _add_subtle_grain(img: Image.Image, strength: int = 10) -> Image.Image:
    arr = np.array(img, dtype=np.int16)
    rng = np.random.default_rng(123)
    noise = rng.integers(-strength, strength + 1, size=arr.shape[:2])
    for c in range(3):
        arr[:, :, c] = np.clip(arr[:, :, c] + noise, 0, 255)
    return Image.fromarray(arr.astype(np.uint8), mode=img.mode)


def _draw_rpg_dialog_card(width: int, height: int, *, dark: bool, out_path: Path) -> None:
    """Cria tela de timeskip autoral inspirada em caixa de diálogo RPG 16-bit (GBA/Pokémon)."""
    bg = (26, 33, 52) if dark else (188, 204, 218)
    box_bg = (36, 44, 68) if dark else (250, 246, 238)
    border_outer = (118, 152, 214) if dark else (59, 77, 107)
    border_inner = (255, 225, 93) if dark else (143, 166, 194)
    shadow = (14, 18, 30) if dark else (120, 138, 158)
    accent = (255, 225, 93)

    img = Image.new("RGB", (width, height), bg)
    draw = ImageDraw.Draw(img)

    # Grade pontilhada sutil ao fundo
    step = 36
    dot_col = (38, 48, 74) if dark else (172, 190, 206)
    for y in range(step, height, step):
        for x in range(step, width, step):
            draw.rectangle([x, y, x + 2, y + 2], fill=dot_col)

    # Caixa central estilo RPG 16-bit
    box_w = int(width * (0.76 if width > height else 0.86))
    box_h = int(height * (0.42 if width > height else 0.28))
    x0 = (width - box_w) // 2
    y0 = (height - box_h) // 2
    x1 = x0 + box_w
    y1 = y0 + box_h

    # Sombra pixelada deslocada
    draw.rectangle([x0 + 12, y0 + 12, x1 + 12, y1 + 12], fill=shadow)
    # Moldura dupla pixelada
    draw.rectangle([x0, y0, x1, y1], fill=border_outer)
    draw.rectangle([x0 + 8, y0 + 8, x1 - 8, y1 - 8], fill=border_inner)
    draw.rectangle([x0 + 16, y0 + 16, x1 - 16, y1 - 16], fill=box_bg)

    # Cantos pixel art decorativos
    for cx, cy in ((x0 + 26, y0 + 26), (x1 - 38, y0 + 26), (x0 + 26, y1 - 38), (x1 - 38, y1 - 38)):
        draw.rectangle([cx, cy, cx + 12, cy + 12], fill=border_outer)

    # Setinha RPG no canto inferior direito (▼)
    ax, ay = x1 - 68, y1 - 54
    draw.polygon([(ax, ay), (ax + 28, ay), (ax + 14, ay + 20)], fill=accent)

    img = _add_subtle_grain(img, strength=7)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path)


def _draw_retro_terminal_card(width: int, height: int, *, dark: bool, out_path: Path) -> None:
    """Cria tela de timeskip autoral estilo Terminal Retrô Dev."""
    bg = (20, 25, 38) if dark else (216, 211, 200)
    win_bg = (28, 35, 52) if dark else (246, 243, 236)
    title_bg = (52, 74, 114) if dark else (86, 114, 148)
    border = (96, 126, 178) if dark else (72, 84, 102)
    shadow = (10, 13, 20) if dark else (152, 147, 136)

    img = Image.new("RGB", (width, height), bg)
    draw = ImageDraw.Draw(img)

    win_w = int(width * (0.74 if width > height else 0.86))
    win_h = int(height * (0.56 if width > height else 0.36))
    x0 = (width - win_w) // 2
    y0 = (height - win_h) // 2
    x1 = x0 + win_w
    y1 = y0 + win_h
    bar_h = 54

    draw.rectangle([x0 + 14, y0 + 14, x1 + 14, y1 + 14], fill=shadow)
    draw.rectangle([x0, y0, x1, y1], fill=border)
    draw.rectangle([x0 + 4, y0 + 4, x1 - 4, y1 - 4], fill=win_bg)
    draw.rectangle([x0 + 4, y0 + 4, x1 - 4, y0 + bar_h], fill=title_bg)

    # 3 botões minimalistas retrô na barra superior
    btn_colors = [(239, 122, 122), (245, 206, 104), (129, 201, 149)]
    for i, col in enumerate(btn_colors):
        bx = x0 + 24 + i * 32
        by = y0 + 20
        draw.ellipse([bx, by, bx + 18, by + 18], fill=col)

    # Linha de prompt + cursor bloco pronto para o texto do timeskip
    prompt_y = y0 + bar_h + 64
    cursor_col = (255, 225, 93) if dark else (86, 114, 148)
    draw.rectangle([x0 + 48, prompt_y, x0 + 66, prompt_y + 34], fill=cursor_col)

    img = _add_subtle_grain(img, strength=8)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path)


def _draw_pixel_grid(grid: list[str], palette: dict[str, tuple[int, int, int, int]], scale: int, out_path: Path) -> None:
    h = len(grid)
    w = len(grid[0])
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    px = img.load()
    for y, row in enumerate(grid):
        for x, ch in enumerate(row):
            if ch in palette:
                px[x, y] = palette[ch]
    big = img.resize((w * scale, h * scale), resample=Image.Resampling.NEAREST)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    big.save(out_path)


def _draw_transparent_intro_overlay(width: int, height: int, *, kind: str, dark: bool, out_path: Path) -> None:
    """Cria janela flutuante (Terminal Retrô ou RPG 16-bit) em PNG com fundo 100% transparente."""
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    if kind == "rpg":
        box_bg = (28, 35, 56, 224) if dark else (250, 246, 238, 228)
        border_outer = (76, 201, 240, 245) if dark else (59, 77, 107, 245)
        border_inner = (255, 110, 199, 235) if dark else (143, 166, 194, 240)
        shadow = (10, 12, 22, 130)
        accent = (255, 110, 199, 255)

        box_w = int(width * (0.68 if width > height else 0.84))
        box_h = int(height * (0.32 if width > height else 0.22))
        x0 = (width - box_w) // 2
        y0 = (height - box_h) // 2
        x1 = x0 + box_w
        y1 = y0 + box_h

        draw.rectangle([x0 + 12, y0 + 12, x1 + 12, y1 + 12], fill=shadow)
        draw.rectangle([x0, y0, x1, y1], fill=border_outer)
        draw.rectangle([x0 + 7, y0 + 7, x1 - 7, y1 - 7], fill=border_inner)
        draw.rectangle([x0 + 14, y0 + 14, x1 - 14, y1 - 14], fill=box_bg)
        ax, ay = x1 - 58, y1 - 46
        draw.polygon([(ax, ay), (ax + 24, ay), (ax + 12, ay + 18)], fill=accent)
    else:
        from PIL import ImageFont

        win_bg = (14, 18, 28, 232) if dark else (246, 243, 236, 236)
        title_bg = (30, 38, 58, 248) if dark else (222, 218, 208, 248)
        border = (76, 201, 240, 235) if dark else (82, 94, 112, 235)
        divider = (56, 72, 104, 220) if dark else (180, 176, 166, 220)
        shadow = (8, 10, 18, 145)
        title_col = (210, 222, 242, 235) if dark else (54, 62, 76, 235)
        prompt_user = (76, 201, 240, 245) if dark else (44, 110, 160, 245)
        prompt_cmd = (255, 110, 199, 245) if dark else (175, 58, 122, 245)

        win_w = int(width * (0.68 if width > height else 0.86))
        win_h = int(height * (0.38 if width > height else 0.26))
        x0 = (width - win_w) // 2
        y0 = (height - win_h) // 2
        x1 = x0 + win_w
        y1 = y0 + win_h
        bar_h = 52

        draw.rectangle([x0 + 16, y0 + 16, x1 + 16, y1 + 16], fill=shadow)
        draw.rectangle([x0, y0, x1, y1], fill=border)
        draw.rectangle([x0 + 3, y0 + 3, x1 - 3, y1 - 3], fill=win_bg)
        draw.rectangle([x0 + 3, y0 + 3, x1 - 3, y0 + bar_h], fill=title_bg)
        draw.line([(x0 + 3, y0 + bar_h), (x1 - 3, y0 + bar_h)], fill=divider, width=2)

        for i, col in enumerate([(255, 110, 199, 255), (255, 159, 67, 255), (76, 201, 240, 255)]):
            bx = x0 + 24 + i * 30
            by = y0 + 18
            draw.ellipse([bx, by, bx + 16, by + 16], fill=col)

        mono_path = LOCAL_KIT_DIR / "01_Fontes" / "JetBrainsMono-Medium.ttf"
        if mono_path.exists():
            f_title = ImageFont.truetype(str(mono_path), 20 if width > height else 22)
            f_prompt = ImageFont.truetype(str(mono_path), 22 if width > height else 24)
            draw.text((x0 + 126, y0 + 14), f"{TERMINAL_HANDLE}: ~/videos — bash", font=f_title, fill=title_col)
            prompt_prefix = f"{TERMINAL_HANDLE}:~$"
            draw.text((x0 + 34, y0 + bar_h + 26), prompt_prefix, font=f_prompt, fill=prompt_user)
            prefix_w = int(draw.textlength(prompt_prefix, font=f_prompt))
            draw.text((x0 + 46 + prefix_w, y0 + bar_h + 26), "./start_video.sh", font=f_prompt, fill=prompt_cmd)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path)


def generate_visual_pack(dir_16x9: Path, dir_9x16: Path, dir_doodles: Path) -> list[Path]:
    """Gera telas de timeskip 16:9 e 9:16 + doodles manuscritos e stickers pixel art PNG."""
    created: list[Path] = []

    # Telas 16:9 (1920x1080) — cheias + versões flutuantes em PNG transparente para intro
    for name, fn, dark in (
        ("timeskip_rpg_16bit_cream_16x9.png", _draw_rpg_dialog_card, False),
        ("timeskip_rpg_16bit_night_16x9.png", _draw_rpg_dialog_card, True),
        ("timeskip_terminal_dev_light_16x9.png", _draw_retro_terminal_card, False),
        ("timeskip_terminal_dev_dark_16x9.png", _draw_retro_terminal_card, True),
    ):
        p = dir_16x9 / name
        fn(1920, 1080, dark=dark, out_path=p)
        created.append(p)

    for name, kind, dark in (
        ("intro_overlay_rpg_cream_16x9.png", "rpg", False),
        ("intro_overlay_rpg_night_16x9.png", "rpg", True),
        ("intro_overlay_terminal_light_16x9.png", "terminal", False),
        ("intro_overlay_terminal_dark_16x9.png", "terminal", True),
    ):
        p = dir_16x9 / name
        _draw_transparent_intro_overlay(1920, 1080, kind=kind, dark=dark, out_path=p)
        created.append(p)

    # Telas 9:16 (1080x1920) — cheias + versões flutuantes em PNG transparente
    for name, fn, dark in (
        ("timeskip_rpg_16bit_cream_9x16.png", _draw_rpg_dialog_card, False),
        ("timeskip_rpg_16bit_night_9x16.png", _draw_rpg_dialog_card, True),
        ("timeskip_terminal_dev_light_9x16.png", _draw_retro_terminal_card, False),
        ("timeskip_terminal_dev_dark_9x16.png", _draw_retro_terminal_card, True),
    ):
        p = dir_9x16 / name
        fn(1080, 1920, dark=dark, out_path=p)
        created.append(p)

    for name, kind, dark in (
        ("intro_overlay_rpg_cream_9x16.png", "rpg", False),
        ("intro_overlay_rpg_night_9x16.png", "rpg", True),
        ("intro_overlay_terminal_light_9x16.png", "terminal", False),
        ("intro_overlay_terminal_dark_9x16.png", "terminal", True),
    ):
        p = dir_9x16 / name
        _draw_transparent_intro_overlay(1080, 1920, kind=kind, dark=dark, out_path=p)
        created.append(p)

    # Pixel Art Stickers (RGBA transparente)
    heart_grid = [
        "............",
        "..KK....KK..",
        ".KRRK..KRRK.",
        "KRWRRKKRRRRK",
        "KRWRRRRRRRRK",
        "KRRRRRRRRRRK",
        ".KRRRRRRRRK.",
        "..KRRRRRRK..",
        "...KRRRRK...",
        "....KRRK....",
        ".....KK.....",
        "............",
    ]
    p = dir_doodles / "sticker_pixel_heart_red.png"
    _draw_pixel_grid(
        heart_grid,
        {"K": (30, 24, 38, 255), "R": (240, 84, 114, 255), "W": (255, 224, 232, 255)},
        scale=36,
        out_path=p,
    )
    created.append(p)

    star_grid = [
        ".....K.....",
        "....KYK....",
        "....KYK....",
        ".KKKYYYK...",
        "KYYYYWYYYK.",
        ".KKYYYYKK..",
        "...KYYK....",
        "..KYKKYK...",
        "..KK..KK...",
    ]
    p = dir_doodles / "sticker_pixel_star_yellow.png"
    _draw_pixel_grid(
        star_grid,
        {"K": (42, 36, 26, 255), "Y": (255, 225, 93, 255), "W": (255, 252, 224, 255)},
        scale=40,
        out_path=p,
    )
    created.append(p)

    coffee_grid = [
        "....S..S....",
        "...S..S.....",
        "..KKKKKKKK..",
        ".KCCCCCCCCKK",
        ".KCCCCCCCCKK",
        ".KWWWWWWWWKK",
        ".KWWWWWWWWK.",
        "..KWWWWWWK..",
        "...KKKKKK...",
        "............",
    ]
    p = dir_doodles / "sticker_pixel_coffee_mug.png"
    _draw_pixel_grid(
        coffee_grid,
        {
            "K": (42, 34, 34, 255),
            "W": (245, 239, 230, 255),
            "C": (132, 86, 60, 255),
            "S": (220, 230, 242, 200),
        },
        scale=40,
        out_path=p,
    )
    created.append(p)

    # Doodles manuscritos (efeito giz / caderno em branco e amarelo pastel)
    def _doodle_canvas(color: tuple[int, int, int, int], kind: str, filename: str) -> None:
        img = Image.new("RGBA", (600, 320), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        rnd = random.Random(filename)
        if kind == "underline":
            pts = [(40 + i * 18, 170 + int(math.sin(i * 0.45) * 14) + rnd.randint(-2, 2)) for i in range(29)]
            for offset in (-2, 0, 2):
                d.line([(x, y + offset) for x, y in pts], fill=color, width=8, joint="curve")
        elif kind == "arrow":
            # Curva suave ascendente-para-direita com ponta alinhada exatamente à tangente final
            pts = [
                (
                    int(70 + i * 19.5),
                    int(235 - math.sin(i / 21.0 * (math.pi * 0.72)) * 125) + rnd.randint(-1, 1),
                )
                for i in range(22)
            ]
            d.line(pts, fill=color, width=11, joint="curve")
            px, py = pts[-3]
            ex, ey = pts[-1]
            angle = math.atan2(ey - py, ex - px)
            head_len = 52
            spread = 0.52  # ~30 graus de abertura natural
            left_tip = (int(ex - head_len * math.cos(angle - spread)), int(ey - head_len * math.sin(angle - spread)))
            right_tip = (int(ex - head_len * math.cos(angle + spread)), int(ey - head_len * math.sin(angle + spread)))
            d.line([left_tip, (ex, ey), right_tip], fill=color, width=11, joint="curve")
        elif kind == "circle":
            pts = []
            for deg in range(0, 385, 8):
                rad = math.radians(deg)
                x = 300 + int(math.cos(rad) * (230 + rnd.randint(-4, 4)))
                y = 160 + int(math.sin(rad) * (105 + rnd.randint(-4, 4)))
                pts.append((x, y))
            d.line(pts, fill=color, width=9, joint="curve")
        elif kind == "sparkles":
            for cx, cy, r in ((180, 150, 58), (340, 110, 42), (430, 205, 34)):
                d.line([(cx - r, cy), (cx + r, cy)], fill=color, width=8)
                d.line([(cx, cy - r), (cx, cy + r)], fill=color, width=8)
                r2 = int(r * 0.55)
                d.line([(cx - r2, cy - r2), (cx + r2, cy + r2)], fill=color, width=5)
                d.line([(cx - r2, cy + r2), (cx + r2, cy - r2)], fill=color, width=5)

        img = img.filter(ImageFilter.GaussianBlur(radius=0.4))
        bbox = img.getbbox()
        if bbox:
            pad = 12
            x0 = max(0, bbox[0] - pad)
            y0 = max(0, bbox[1] - pad)
            x1 = min(img.width, bbox[2] + pad)
            y1 = min(img.height, bbox[3] + pad)
            img = img.crop((x0, y0, x1, y1))
        out = dir_doodles / filename
        out.parent.mkdir(parents=True, exist_ok=True)
        img.save(out)
        created.append(out)

    white = (255, 255, 255, 240)
    pastel_yellow = (255, 225, 93, 245)
    _doodle_canvas(white, "underline", "doodle_underline_white.png")
    _doodle_canvas(pastel_yellow, "underline", "doodle_underline_yellow.png")
    _doodle_canvas(white, "arrow", "doodle_arrow_curved_white.png")
    _doodle_canvas(pastel_yellow, "arrow", "doodle_arrow_curved_yellow.png")
    _doodle_canvas(pastel_yellow, "circle", "doodle_circle_highlight_yellow.png")
    _doodle_canvas(white, "sparkles", "doodle_sparkles_white.png")

    return created


# ---------------------------------------------------------------------------
# 3. Downloads (Google Fonts OFL + Lo-Fi CC0 do Internet Archive)
# ---------------------------------------------------------------------------

def download_google_fonts(fonts_dir: Path) -> list[Path]:
    """Baixa fontes estáticas `.ttf` via Google Fonts CSS API (compatíveis com libass no Windows)."""
    import re

    fonts_dir.mkdir(parents=True, exist_ok=True)
    downloaded: list[Path] = []
    for filename, family_query in GOOGLE_FONTS_CSS.items():
        dest = fonts_dir / filename
        if dest.exists() and dest.stat().st_size > 10_000:
            print(f"[SKIP] Fonte já existe: {filename}")
            downloaded.append(dest)
            continue
        try:
            css_url = f"https://fonts.googleapis.com/css2?family={family_query}"
            req = urllib.request.Request(css_url, headers={"User-Agent": "Mozilla/4.0"})
            with urllib.request.urlopen(req, timeout=20) as resp:
                css = resp.read().decode("utf-8", errors="ignore")
            urls = re.findall(r"https://fonts\.gstatic\.com/[^\s\)\'\"]+\.ttf", css)
            if not urls:
                print(f"[AVISO] Nenhum .ttf encontrado para {filename}")
                continue
            print(f"[GET] Baixando fonte estática {filename}...")
            with urllib.request.urlopen(urllib.request.Request(urls[0], headers={"User-Agent": "Mozilla/5.0"}), timeout=30) as resp:
                dest.write_bytes(resp.read())
            downloaded.append(dest)
        except Exception as exc:
            print(f"[AVISO] Falha ao baixar {filename}: {exc}")
    return downloaded


def download_archive_lofi_cc0(bgm_dir: Path, max_tracks: int = 2) -> list[Path]:
    """Busca e baixa faixas Lo-Fi em Domínio Público / CC0 no Internet Archive."""
    bgm_dir.mkdir(parents=True, exist_ok=True)
    downloaded: list[Path] = []
    query = urllib.parse.quote('lofi AND mediatype:audio AND licenseurl:(*publicdomain* OR *zero*)')
    search_url = f"https://archive.org/advancedsearch.php?q={query}&fl[]=identifier&fl[]=title&rows=8&output=json"

    try:
        req = urllib.request.Request(search_url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        docs = data.get("response", {}).get("docs", [])
    except Exception as exc:
        print(f"[AVISO] Não foi possível consultar Internet Archive ({exc}); mantendo apenas loops Lo-Fi originais.")
        return downloaded

    for doc in docs:
        if len(downloaded) >= max_tracks:
            break
        ident = doc.get("identifier")
        if not ident:
            continue
        try:
            meta_url = f"https://archive.org/metadata/{ident}"
            with urllib.request.urlopen(urllib.request.Request(meta_url, headers={"User-Agent": "Mozilla/5.0"}), timeout=20) as resp:
                meta = json.loads(resp.read().decode("utf-8"))
            mp3_files = [
                f for f in meta.get("files", [])
                if str(f.get("name", "")).lower().endswith(".mp3")
                and int(f.get("size") or 0) < 12 * 1024 * 1024
                and int(f.get("size") or 0) > 200_000
            ]
            if not mp3_files:
                continue
            chosen = mp3_files[0]["name"]
            safe_name = f"bgm_lofi_cc0_{ident[:24]}.mp3".replace(" ", "_")
            dest = bgm_dir / safe_name
            if not dest.exists():
                dl_url = f"https://archive.org/download/{ident}/{urllib.parse.quote(chosen)}"
                print(f"[GET] Baixando BGM Lo-Fi CC0: {safe_name}...")
                with urllib.request.urlopen(urllib.request.Request(dl_url, headers={"User-Agent": "Mozilla/5.0"}), timeout=45) as resp:
                    dest.write_bytes(resp.read())
            downloaded.append(dest)
        except Exception as exc:
            print(f"[AVISO] Pulando item {ident}: {exc}")

    return downloaded


# ---------------------------------------------------------------------------
# 4. Upload organizado para o Google Drive + registro em assets_sources.json
# ---------------------------------------------------------------------------

def _get_or_create_folder(service, name: str, parent_id: str | None = None) -> str:
    safe_name = name.replace("'", "\\'")
    parent_clause = f"'{parent_id}' in parents and " if parent_id else "'root' in parents and "
    q = f"{parent_clause}name = '{safe_name}' and mimeType = 'application/vnd.google-apps.folder' and trashed = false"
    found = service.files().list(q=q, spaces="drive", fields="files(id,name)", pageSize=1).execute().get("files", [])
    if found:
        return found[0]["id"]
    body: dict[str, object] = {"name": name, "mimeType": "application/vnd.google-apps.folder"}
    if parent_id:
        body["parents"] = [parent_id]
    created = service.files().create(body=body, fields="id").execute()
    return created["id"]


def upload_kit_to_drive() -> str:
    from googleapiclient.http import MediaFileUpload

    settings = load_settings(require_secrets=False)
    drive = GoogleDriveClient(settings)
    service = drive.authenticate(interactive=False)

    root_id = _get_or_create_folder(service, KIT_ROOT_NAME)
    print(f"[DRIVE] Pasta raiz pronta: {KIT_ROOT_NAME} (id={root_id})")

    uploaded = 0
    for subdir in sorted(p for p in LOCAL_KIT_DIR.iterdir() if p.is_dir()):
        sub_id = _get_or_create_folder(service, subdir.name, parent_id=root_id)
        existing = (
            service.files()
            .list(
                q=f"'{sub_id}' in parents and trashed = false",
                spaces="drive",
                fields="files(id,name)",
                pageSize=200,
            )
            .execute()
            .get("files", [])
        )
        existing_names = {f["name"] for f in existing}

        for file_path in sorted(p for p in subdir.iterdir() if p.is_file()):
            if file_path.name in existing_names:
                print(f"[DRIVE SKIP] {subdir.name}/{file_path.name}")
                continue
            print(f"[DRIVE UP]   {subdir.name}/{file_path.name}")
            media = MediaFileUpload(str(file_path), resumable=True)
            service.files().create(
                body={"name": file_path.name, "parents": [sub_id]},
                media_body=media,
                fields="id",
            ).execute()
            uploaded += 1

    # Registra a nova pasta em assets_sources.json se ainda não estiver lá
    sources_path = settings.assets_sources_file
    sources = json.loads(sources_path.read_text(encoding="utf-8"))
    existing_ids = {f["id"] for f in sources.get("folders", []) if isinstance(f, dict)}
    if root_id not in existing_ids:
        sources["folders"].append(
            {
                "id": root_id,
                "url": f"https://drive.google.com/drive/folders/{root_id}?usp=drive_link",
            }
        )
        sources_path.write_text(json.dumps(sources, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"[OK] Nova pasta adicionada em {sources_path.name}")

    # Reindexa o catálogo local (sem precisar baixar de novo pois já está em assets/drive/)
    manager = AssetsManager(settings, drive_client=drive)
    items = manager._index_directory(settings.assets_dir / "drive")
    manager._save_catalog(items)
    print(f"[OK] Upload concluído ({uploaded} novos arquivos). Catálogo atualizado: {len(items)} insumos.")
    print(f"Link da pasta no Drive: https://drive.google.com/drive/folders/{root_id}")
    return root_id


def sync_fixes_to_drive() -> None:
    """Atualiza no Drive os arquivos corrigidos (arrows + midnight_desk) e remove a trilha barulhenta."""
    from googleapiclient.http import MediaFileUpload

    settings = load_settings(require_secrets=False)
    drive = GoogleDriveClient(settings)
    service = drive.authenticate(interactive=False)

    root_id = _get_or_create_folder(service, KIT_ROOT_NAME)

    # 1. Remove a trilha barulhenta localmente e no Drive
    noisy_name = "bgm_lofi_cc0_gt563Deafness-EvilGirl.mp3"
    noisy_local = LOCAL_KIT_DIR / "06_BGM_Lofi" / noisy_name
    if noisy_local.exists():
        noisy_local.unlink()
        print(f"[LOCAL DEL]  06_BGM_Lofi/{noisy_name}")

    bgm_sub_id = _get_or_create_folder(service, "06_BGM_Lofi", parent_id=root_id)
    found_noisy = (
        service.files()
        .list(q=f"'{bgm_sub_id}' in parents and name = '{noisy_name}' and trashed = false", fields="files(id,name)")
        .execute()
        .get("files", [])
    )
    for item in found_noisy:
        service.files().update(fileId=item["id"], body={"trashed": True}).execute()
        print(f"[DRIVE DEL]  06_BGM_Lofi/{noisy_name} (lixeira)")

    # 2. Substitui arquivos atualizados no Drive (arrows corrigidas + midnight_desk nova)
    updates = [
        ("04_Doodles_Stickers_PNG", "doodle_arrow_curved_white.png"),
        ("04_Doodles_Stickers_PNG", "doodle_arrow_curved_yellow.png"),
        ("06_BGM_Lofi", "bgm_lofi_midnight_desk_original.mp3"),
    ]
    for sub_name, fname in updates:
        sub_id = _get_or_create_folder(service, sub_name, parent_id=root_id)
        local_file = LOCAL_KIT_DIR / sub_name / fname
        if not local_file.exists():
            continue
        existing = (
            service.files()
            .list(q=f"'{sub_id}' in parents and name = '{fname}' and trashed = false", fields="files(id,name)")
            .execute()
            .get("files", [])
        )
        media = MediaFileUpload(str(local_file), resumable=True)
        if existing:
            service.files().update(fileId=existing[0]["id"], media_body=media).execute()
            print(f"[DRIVE UPD]  {sub_name}/{fname}")
        else:
            service.files().create(body={"name": fname, "parents": [sub_id]}, media_body=media, fields="id").execute()
            print(f"[DRIVE NEW]  {sub_name}/{fname}")

    # 3. Reindexa catalog.json
    manager = AssetsManager(settings, drive_client=drive)
    items = manager._index_directory(settings.assets_dir / "drive")
    manager._save_catalog(items)
    print(f"[OK] Ajustes sincronizados no Drive. Catálogo atualizado: {len(items)} insumos.")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--generate", action="store_true")
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--upload", action="store_true")
    parser.add_argument("--fix-review", action="store_true")
    args = parser.parse_args()

    if args.generate:
        v = generate_visual_pack(
            LOCAL_KIT_DIR / "02_Telas_Timeskip_16x9",
            LOCAL_KIT_DIR / "03_Telas_Timeskip_9x16",
            LOCAL_KIT_DIR / "04_Doodles_Stickers_PNG",
        )
        s = generate_sfx_pack(LOCAL_KIT_DIR / "05_SFX_8bit_Analogico")
        b = generate_lofi_bgm_loops(LOCAL_KIT_DIR / "06_BGM_Lofi")
        print(f"[OK] Gerados localmente: {len(v)} visuais, {len(s)} SFX, {len(b)} BGM originais.")

    if args.download:
        f = download_google_fonts(LOCAL_KIT_DIR / "01_Fontes")
        b_cc0 = download_archive_lofi_cc0(LOCAL_KIT_DIR / "06_BGM_Lofi", max_tracks=2)
        print(f"[OK] Baixados: {len(f)} fontes Google Fonts, {len(b_cc0)} trilhas Lo-Fi CC0.")

    if args.upload:
        upload_kit_to_drive()

    if args.fix_review:
        generate_visual_pack(
            LOCAL_KIT_DIR / "02_Telas_Timeskip_16x9",
            LOCAL_KIT_DIR / "03_Telas_Timeskip_9x16",
            LOCAL_KIT_DIR / "04_Doodles_Stickers_PNG",
        )
        generate_lofi_bgm_loops(LOCAL_KIT_DIR / "06_BGM_Lofi")
        sync_fixes_to_drive()

    return 0


if __name__ == "__main__":
    sys.exit(main())
