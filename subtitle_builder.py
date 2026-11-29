"""Remapeamento de timestamps pós-corte e geração de legendas + textos estilizados `.ass`.

Suporta:
- Legendas 16:9 (`minimal_bottom`): Sentence case discreta no terço inferior, branca com sombra suave (~35%).
- Legendas 9:16 (`reels_yellow`, `reels_white`): Bold centralizada, 3-5 palavras por frame, destaque dinâmico.
- Textos sobrepostos (`text_overlays`):
  - `chapter_handwritten`: Caveat / Patrick Hand (títulos de capítulo e anotações estilo giz/caderno).
  - `irony_callout`: Playfair Display Italic para ironias e dúvidas.
  - `timeskip_text`: JetBrains Mono / VT323 para telas retrô (RPG 16-bit / Terminal).
- Paleta de cores de destaque do canal: amarelo (#FFE15D), rosa LED (#FF6EC7), azul LED (#4CC9F0),
  laranja solarizado (#FF9F43) e branco (#FFFFFF).
"""

from __future__ import annotations

import re
from pathlib import Path

from models import (
    AccentColor,
    CutSegment,
    EditPlan,
    IntroCardConfig,
    SubtitleConfig,
    SubtitleReplacement,
    TextOverlayCue,
    WordTimestamp,
)

# Formato ASS: &HAABBGGRR (alpha=00 totalmente opaco)
ACCENT_ASS_COLORS: dict[AccentColor, str] = {
    "blue": "&H00F0C94C",    # #4CC9F0 (azul LED RGB)
    "pink": "&H00C76EFF",    # #FF6EC7 (rosa LED RGB)
    "orange": "&H00439FFF",  # #FF9F43 (laranja lâmpada solarizada)
    "purple": "&H00FF88B3",  # #B388FF (roxo neon suave)
    "white": "&H00FFFFFF",   # #FFFFFF
    "yellow": "&H005DE1FF",  # #FFE15D (amarelo pastel)
}


def remap_words_to_edited_timeline(
    words: list[WordTimestamp],
    segments: list[CutSegment],
) -> list[WordTimestamp]:
    """Remapeia timestamps das palavras originais para a linha do tempo pós-jump-cut."""
    remapped: list[WordTimestamp] = []
    timeline_offset = 0.0

    for seg in segments:
        seg_duration = max(0.0, seg.end - seg.start)
        if seg_duration <= 0.0:
            continue

        for word in words:
            if word.end <= seg.start or word.start >= seg.end:
                continue
            clipped_start = max(word.start, seg.start)
            clipped_end = min(word.end, seg.end)
            if clipped_end - clipped_start < 0.02:
                continue

            new_start = timeline_offset + (clipped_start - seg.start)
            new_end = timeline_offset + (clipped_end - seg.start)
            remapped.append(
                WordTimestamp(
                    word=word.word,
                    start=round(new_start, 3),
                    end=round(new_end, 3),
                )
            )

        timeline_offset += seg_duration

    return remapped


def _group_words_into_chunks(
    words: list[WordTimestamp],
    *,
    max_words: int = 4,
    max_gap: float = 0.55,
) -> list[list[WordTimestamp]]:
    """Agrupa palavras em blocos curtos para leitura fluida."""
    chunks: list[list[WordTimestamp]] = []
    current: list[WordTimestamp] = []

    for word in words:
        if current:
            gap = word.start - current[-1].end
            ends_sentence = current[-1].word.endswith((".", "!", "?"))
            if len(current) >= max_words or gap > max_gap or ends_sentence:
                chunks.append(current)
                current = []
        current.append(word)

    if current:
        chunks.append(current)
    return chunks


def _format_ass_time(seconds: float) -> str:
    """Converte segundos em formato ASS `H:MM:SS.cc`."""
    total_cs = max(0, int(round(seconds * 100)))
    hours = total_cs // 360000
    minutes = (total_cs % 360000) // 6000
    secs = (total_cs % 6000) // 100
    cs = total_cs % 100
    return f"{hours}:{minutes:02d}:{secs:02d}.{cs:02d}"


def _escape_ass_text(text: str) -> str:
    return text.replace("\\", r"\\").replace("{", r"\{").replace("}", r"\}").replace("\n", r"\N")


_FONT_ALIASES: dict[str, str] = {
    "pressstart2p": "Press Start 2P",
    "press start 2p": "Press Start 2P",
    "vt323": "VT323",
    "montserrat": "Montserrat",
    "montserrat bold": "Montserrat",
    "montserrat medium": "Montserrat",
    "inter": "Inter",
    "caveat": "Caveat",
    "patrickhand": "Patrick Hand",
    "patrick hand": "Patrick Hand",
    "playfair": "Playfair Display",
    "playfair display": "Playfair Display",
    "jetbrainsmono": "JetBrains Mono",
    "jetbrains mono": "JetBrains Mono",
}


def _canonical_font_name(name: str | None, fallback: str) -> str:
    if not name or not name.strip():
        return fallback
    key = re.sub(r"[_-]+", " ", name.strip().lower())
    return _FONT_ALIASES.get(key, _FONT_ALIASES.get(key.replace(" ", ""), name.strip()))


def _position_alignment(position: str) -> int:
    mapping = {
        "top_left": 7,
        "top": 8,
        "top_right": 9,
        "center": 5,
        "bottom": 2,
    }
    return mapping.get(position, 8)


def _normalize_token(token: str) -> str:
    return re.sub(r"[^\wÀ-ÿ]+", "", token.lower())


def apply_subtitle_replacements(
    words: list[WordTimestamp],
    replacements: list[SubtitleReplacement],
) -> list[WordTimestamp]:
    """Aplica correções ortográficas (palavra única ou expressão) preservando timestamps."""
    if not words or not replacements:
        return words

    current = list(words)
    for rep in replacements:
        wrong_tokens = [_normalize_token(t) for t in rep.wrong.strip().split() if _normalize_token(t)]
        correct_tokens = rep.correct.strip().split()
        if not wrong_tokens or not correct_tokens:
            continue

        n_wrong = len(wrong_tokens)
        out: list[WordTimestamp] = []
        i = 0
        while i < len(current):
            window = current[i : i + n_wrong]
            if len(window) == n_wrong and [_normalize_token(w.word) for w in window] == wrong_tokens:
                # Preserva pontuação final da última palavra do trecho substituído
                trailing_punct_match = re.search(r"([.,!?;:]+)$", window[-1].word)
                trailing_punct = trailing_punct_match.group(1) if trailing_punct_match else ""
                span_start = window[0].start
                span_end = max(window[-1].end, span_start + 0.05)
                step = (span_end - span_start) / len(correct_tokens)
                for idx, c_tok in enumerate(correct_tokens):
                    text_tok = c_tok + (trailing_punct if idx == len(correct_tokens) - 1 and not c_tok.endswith(trailing_punct) else "")
                    out.append(
                        WordTimestamp(
                            word=text_tok,
                            start=round(span_start + idx * step, 3),
                            end=round(span_start + (idx + 1) * step, 3),
                        )
                    )
                i += n_wrong
            else:
                out.append(current[i])
                i += 1
        current = out

    return current


def snap_impact_cues_to_words(plan: EditPlan, original_words: list[WordTimestamp]) -> EditPlan:
    """Alinha `impact_word` (e SFX pareado) ao milissegundo exato da palavra falada na timeline pós-corte."""
    if not plan.text_overlays or not original_words:
        return plan

    remapped = remap_words_to_edited_timeline(original_words, plan.segments)
    if plan.subtitle_replacements:
        remapped = apply_subtitle_replacements(remapped, plan.subtitle_replacements)
    if not remapped:
        return plan

    norm_words = [_normalize_token(w.word) for w in remapped]
    new_overlays: list[TextOverlayCue] = []
    sfx_shifts: list[tuple[float, float]] = []

    for ov in plan.text_overlays:
        if ov.kind != "impact_word":
            new_overlays.append(ov)
            continue

        target_tokens = [_normalize_token(t) for t in ov.text.split() if len(_normalize_token(t)) >= 3]
        best_start: float | None = None
        best_dist = 6.0  # busca dentro de ±6s do timestamp estimado pelo Gemini

        if target_tokens:
            first_tok = target_tokens[0]
            for idx, nw in enumerate(norm_words):
                if nw == first_tok or (len(first_tok) >= 5 and nw.startswith(first_tok[:5])):
                    cand_start = remapped[idx].start
                    dist = abs(cand_start - ov.start)
                    if dist < best_dist:
                        best_dist = dist
                        best_start = cand_start

        if best_start is not None:
            dur = max(0.6, ov.end - ov.start)
            snapped_start = round(best_start, 3)
            snapped_end = round(min(plan.edited_duration, snapped_start + dur), 3)
            sfx_shifts.append((ov.start, snapped_start))
            new_overlays.append(ov.model_copy(update={"start": snapped_start, "end": snapped_end}))
        else:
            new_overlays.append(ov)

    new_audio_cues = list(plan.audio_cues)
    if sfx_shifts:
        updated_audio = []
        for cue in new_audio_cues:
            if cue.kind == "sfx":
                matched_new = next((new_t for old_t, new_t in sfx_shifts if abs(cue.start - old_t) <= 0.25), None)
                if matched_new is not None:
                    cue = cue.model_copy(update={"start": matched_new})
            updated_audio.append(cue)
        new_audio_cues = updated_audio

    return plan.model_copy(update={"text_overlays": new_overlays, "audio_cues": new_audio_cues})


def compute_typewriter_schedule(text: str, total_duration: float) -> list[tuple[float, str]]:
    """Calcula os timestamps exatos de cada caractere digitado na tela de abertura."""
    clean = text.strip()
    if not clean:
        return []
    start_delay = 0.30
    hold_tail = 0.85
    typing_window = max(0.5, total_duration - start_delay - hold_tail)
    step = min(0.085, typing_window / max(1, len(clean)))
    schedule: list[tuple[float, str]] = []
    for idx, ch in enumerate(clean):
        schedule.append((round(start_delay + idx * step, 3), ch))
    return schedule


def build_ass_subtitles(
    *,
    words: list[WordTimestamp],
    segments: list[CutSegment],
    config: SubtitleConfig,
    play_res_x: int,
    play_res_y: int,
    output_path: Path,
    text_overlays: list[TextOverlayCue] | None = None,
    subtitle_replacements: list[SubtitleReplacement] | None = None,
    intro_card: IntroCardConfig | None = None,
    watermark_text: str = "",
) -> Path | None:
    """Gera o arquivo `.ass` estilizado com abertura animada (typewriter), legendas e overlays."""
    text_overlays = text_overlays or []
    has_intro = bool(intro_card and intro_card.enabled and intro_card.text.strip())
    total_video_dur = sum(max(0.0, s.end - s.start) for s in segments)

    subtitles_active = config.enabled and config.style != "none"
    remapped = remap_words_to_edited_timeline(words, segments) if subtitles_active else []
    if remapped and subtitle_replacements:
        remapped = apply_subtitle_replacements(remapped, subtitle_replacements)

    if not remapped and not text_overlays and not has_intro:
        return None

    is_vertical = play_res_y > play_res_x
    base_scale = play_res_x if is_vertical else play_res_y
    accent_ass = ACCENT_ASS_COLORS.get(config.accent_color, ACCENT_ASS_COLORS["yellow"])

    scale_mult = min(max(config.font_scale, 0.7), 1.6)

    if config.style == "minimal_bottom":
        # 16:9 clean minimalista: Sentence case, discreta no terço inferior
        font_name = _canonical_font_name(config.font_name, "Inter")
        font_size = max(24, int(base_scale * 0.044 * scale_mult))
        bold_flag = -1 if "bold" in (config.font_name or "").lower() else 0
        outline = 0.8 if config.outline else 0.0
        shadow = max(1.5, round(font_size * 0.045, 1)) if config.outline else 0.0
        back_color = "&HA6000000" if config.outline else "&H00000000"
        alignment = 2
        margin_v = int(play_res_y * 0.065)
        primary_color = "&H00FFFFFF"
        highlight_color = accent_ass
        uppercase = False
        max_words = max(config.max_words_per_line, 8)
    elif config.style == "reels_white":
        # Bold centralizado (sem contorno preto quando outline=False)
        font_name = _canonical_font_name(config.font_name, "Montserrat")
        font_size = max(32, int(base_scale * (0.060 if is_vertical else 0.070) * scale_mult))
        bold_flag = -1
        outline = max(2.5, round(font_size * 0.065, 1)) if config.outline else 0.0
        shadow = max(1.5, round(font_size * 0.03, 1)) if config.outline else 0.0
        back_color = "&H80000000" if config.outline else "&H00000000"
        alignment = 2
        margin_v = int(play_res_y * (0.20 if is_vertical else 0.08))
        primary_color = "&H00FFFFFF"
        highlight_color = accent_ass if config.accent_color != "white" else "&H00FFFFFF"
        uppercase = False
        max_words = min(config.max_words_per_line, 3 if is_vertical else 5)
    else:  # reels_yellow (ou destaque colorido)
        font_name = _canonical_font_name(config.font_name, "Montserrat")
        font_size = max(32, int(base_scale * (0.062 if is_vertical else 0.072) * scale_mult))
        bold_flag = -1
        outline = max(3.0, round(font_size * 0.08, 1)) if config.outline else 0.0
        shadow = max(2.0, round(font_size * 0.04, 1)) if config.outline else 0.0
        back_color = "&H80000000" if config.outline else "&H00000000"
        alignment = 2
        margin_v = int(play_res_y * (0.20 if is_vertical else 0.08))
        primary_color = "&H00FFFFFF"
        highlight_color = accent_ass
        uppercase = True
        max_words = min(config.max_words_per_line, 3 if is_vertical else 5)

    margin_lr = int(play_res_x * (0.09 if is_vertical else 0.07))

    # Estilos adicionais para os overlays autorais (capítulos, ironias, timeskip)
    chapter_size = max(42, int(base_scale * 0.085))
    irony_size = max(38, int(base_scale * 0.078))
    timeskip_size = max(34, int(base_scale * 0.062))

    header = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {play_res_x}",
        f"PlayResY: {play_res_y}",
        "ScaledBorderAndShadow: yes",
        "WrapStyle: 0",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding",
        (
            f"Style: Default,{font_name},{font_size},{primary_color},{highlight_color},&H00000000,{back_color},"
            f"{bold_flag},0,0,0,100,100,0,0,1,{outline},{shadow},{alignment},{margin_lr},{margin_lr},{margin_v},1"
        ),
        (
            f"Style: ChapterHandwritten,Caveat,{chapter_size},&H00FFFFFF,&H005DE1FF,&H00181818,&H90000000,"
            f"-1,0,0,0,100,100,1,0,1,2.5,2.5,5,{margin_lr},{margin_lr},{int(play_res_y * 0.10)},1"
        ),
        (
            f"Style: IronyCallout,Playfair Display,{irony_size},&H005DE1FF,&H00FFFFFF,&H00121212,&H90000000,"
            f"0,-1,0,0,100,100,0,0,1,2.5,2.5,5,{margin_lr},{margin_lr},{int(play_res_y * 0.14)},1"
        ),
        (
            f"Style: TimeskipMono,VT323,{timeskip_size},&H00222630,&H005DE1FF,&H00000000,&H00000000,"
            f"0,0,0,0,100,100,1,0,1,0,0,5,{int(play_res_x * 0.14)},{int(play_res_x * 0.14)},{int(play_res_y * 0.12)},1"
        ),
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]

    events: list[str] = []

    # Abertura animada caractere-por-caractere + assinatura opcional após sumir
    if has_intro and intro_card is not None:
        clean_intro_text = intro_card.text.strip().lstrip(">▸•- ").strip()
        schedule = compute_typewriter_schedule(clean_intro_text, intro_card.duration)
        is_dark = intro_card.style in ("terminal_dark", "rpg_night")
        is_rpg = intro_card.style.startswith("rpg_")
        intro_font = "VT323" if is_rpg else "JetBrains Mono"
        intro_fs = max(40, int(base_scale * (0.088 if is_rpg else 0.052)))
        intro_color = "&H00F4F6FA" if is_dark else "&H00382B22"
        cursor_color = ACCENT_ASS_COLORS["pink"] if is_dark else "&H006B4D3B"

        typed = ""
        for idx, (ch_time, ch) in enumerate(schedule):
            typed += ch
            ev_end = schedule[idx + 1][0] if idx + 1 < len(schedule) else intro_card.duration
            safe_typed = _escape_ass_text(typed)
            cursor_str = f"{{\\c{cursor_color}}}█" if (idx % 2 == 0 or idx == len(schedule) - 1) else " "
            if is_rpg:
                tags = f"{{\\an5\\fn{intro_font}\\fs{intro_fs}\\c{intro_color}\\bord0\\shad0}}"
            else:
                term_x = int(play_res_x * (0.105 if is_vertical else 0.178))
                term_y = int(play_res_y * (0.445 if not is_vertical else 0.435))
                term_fs = max(20, int(base_scale * 0.032))
                tags = f"{{\\an7\\pos({term_x},{term_y})\\fn{intro_font}\\fs{term_fs}\\c{intro_color}\\bord0\\shad0}}"
            events.append(
                f"Dialogue: 3,{_format_ass_time(ch_time)},{_format_ass_time(ev_end)},TimeskipMono,,0,0,0,,{tags}{safe_typed}{cursor_str}"
            )

        clean_wm = watermark_text.strip()
        if intro_card.show_watermark and clean_wm and total_video_dur > intro_card.duration:
            wm_x = int(play_res_x * 0.04)
            wm_y = int(play_res_y * 0.66)
            wm_fs = max(32, int(base_scale * 0.060))
            wm_start = intro_card.duration + 0.15
            wm_end = min(total_video_dur, wm_start + 3.2)
            wm_tags = f"{{\\an4\\pos({wm_x},{wm_y})\\fnVT323\\fs{wm_fs}\\c&H18FFFFFF\\bord0\\shad0\\fad(350,450)}}"
            events.append(
                f"Dialogue: 1,{_format_ass_time(wm_start)},{_format_ass_time(wm_end)},TimeskipMono,,0,0,0,,{wm_tags}{_escape_ass_text(clean_wm)}"
            )

    # 1. Legendas de fala (Layer 0)
    if remapped:
        chunks = _group_words_into_chunks(remapped, max_words=max_words)
        for chunk in chunks:
            if config.highlight_active_word:
                for active_idx, active_word in enumerate(chunk):
                    ev_start = active_word.start
                    ev_end = chunk[active_idx + 1].start if active_idx + 1 < len(chunk) else active_word.end
                    if ev_end <= ev_start:
                        ev_end = ev_start + 0.08

                    rendered_tokens: list[str] = []
                    for idx, w in enumerate(chunk):
                        txt = _escape_ass_text(w.word.upper() if uppercase else w.word)
                        if idx == active_idx:
                            rendered_tokens.append(
                                f"{{\\c{highlight_color}\\fscx106\\fscy106}}{txt}{{\\c{primary_color}\\fscx100\\fscy100}}"
                            )
                        else:
                            rendered_tokens.append(txt)

                    line_text = " ".join(rendered_tokens)
                    events.append(
                        f"Dialogue: 0,{_format_ass_time(ev_start)},{_format_ass_time(ev_end)},Default,,0,0,0,,{line_text}"
                    )
            else:
                ev_start = chunk[0].start
                ev_end = max(chunk[-1].end, ev_start + 0.1)
                line_text = " ".join(
                    _escape_ass_text(w.word.upper() if uppercase else w.word) for w in chunk
                )
                events.append(
                    f"Dialogue: 0,{_format_ass_time(ev_start)},{_format_ass_time(ev_end)},Default,,0,0,0,,{line_text}"
                )

    # 2. Overlays de texto estilizados (Layer 2 — acima das legendas)
    for ov in text_overlays:
        ov_color = ACCENT_ASS_COLORS.get(ov.accent_color, ACCENT_ASS_COLORS["blue"])
        align = _position_alignment(ov.position)
        safe_txt = _escape_ass_text(ov.text)

        if ov.kind == "chapter_handwritten":
            style_name = "ChapterHandwritten"
            default_fn = "Caveat"
        elif ov.kind == "irony_callout":
            style_name = "IronyCallout"
            default_fn = "Playfair Display"
        elif ov.kind == "retro_pixel":
            style_name = "TimeskipMono"
            default_fn = "Press Start 2P"
        elif ov.kind == "impact_word":
            style_name = "TimeskipMono"
            default_fn = "VT323"
        else:  # timeskip_text
            style_name = "TimeskipMono"
            default_fn = "JetBrains Mono"

        chosen_fn = _canonical_font_name(ov.font_name, default_fn)
        if ov.kind == "impact_word":
            fs = max(44, int(base_scale * (0.068 if chosen_fn == "Press Start 2P" else 0.115)))
            size_tag = f"\\fs{fs}"
            anim_tag = "\\fscx75\\fscy75\\t(0,110,\\fscx106\\fscy106)\\t(110,180,\\fscx100\\fscy100)\\fad(60,120)"
        else:
            size_tag = f"\\fs{max(24, int(base_scale * 0.045))}" if chosen_fn == "Press Start 2P" else (
                f"\\fs{max(38, int(base_scale * 0.078))}" if chosen_fn == "VT323" else ""
            )
            anim_tag = "\\fad(140,140)"

        border_tag = "" if ov.outline else "\\bord0\\shad0"
        ov_margin_v = int(play_res_y * 0.24) if ov.position == "bottom" else int(play_res_y * 0.08)

        tags = f"{{\\an{align}\\fn{chosen_fn}{size_tag}\\c{ov_color}{border_tag}{anim_tag}}}"
        events.append(
            f"Dialogue: 2,{_format_ass_time(ov.start)},{_format_ass_time(ov.end)},{style_name},,0,0,{ov_margin_v},,{tags}{safe_txt}"
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(header + events) + "\n", encoding="utf-8")
    return output_path
