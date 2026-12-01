"""Schemas Pydantic compartilhados entre transcrição, Gemini AI Director, legendas e FFmpeg."""

from __future__ import annotations

from pathlib import Path
import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator

AccentColor = Literal[
    "blue",
    "pink",
    "soft_pink",
    "lime",
    "olive",
    "orange",
    "purple",
    "white",
    "yellow",
]
FramedCardBackdropPreset = Literal[
    "soft_pink",
    "lime",
    "olive",
    "white",
    "black",
    "hot_pink",
    "magenta",
    "electric_purple",
    "cobalt_blue",
    "sun_orange",
    "acid_yellow",
    "cream",
    "charcoal",
]
FRAMED_CARD_BACKDROP_HEX: dict[str, str] = {
    "soft_pink": "#E89EB8",
    "lime": "#89F336",
    "olive": "#3D4127",
    "white": "#FFFFFF",
    "black": "#000000",
    "hot_pink": "#FF007F",
    "magenta": "#E1007A",
    "electric_purple": "#7B2CBF",
    "cobalt_blue": "#2563EB",
    "sun_orange": "#FF5E1A",
    "acid_yellow": "#FFE15D",
    "cream": "#FAF5EE",
    "charcoal": "#141418",
}
_HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
_UNSAFE_CSS_FONT_RE = re.compile(r"['\"\\;{}<>]")


def _sanitize_font_name(value: str | None, *, fallback: str | None = None) -> str | None:
    if value is None:
        return fallback
    cleaned = _UNSAFE_CSS_FONT_RE.sub("", value).strip()
    return cleaned or fallback


def _sanitize_hex_color(value: str | None) -> str | None:
    if not value:
        return None
    candidate = value.strip()
    return candidate.upper() if _HEX_COLOR_RE.match(candidate) else None


class WordTimestamp(BaseModel):
    """Palavra individual transcrita com timestamps no vídeo original (segundos)."""

    word: str
    start: float = Field(ge=0.0)
    end: float = Field(ge=0.0)


class TranscriptSegment(BaseModel):
    """Frase ou bloco transcrito com lista de palavras."""

    start: float = Field(ge=0.0)
    end: float = Field(ge=0.0)
    text: str
    words: list[WordTimestamp] = Field(default_factory=list)


class Transcript(BaseModel):
    """Transcrição completa do vídeo original."""

    language: str = "pt"
    duration: float = Field(ge=0.0)
    full_text: str = ""
    segments: list[TranscriptSegment] = Field(default_factory=list)

    def all_words(self) -> list[WordTimestamp]:
        """Retorna todas as palavras ordenadas por timestamp inicial."""
        words: list[WordTimestamp] = []
        for seg in self.segments:
            if seg.words:
                words.extend(seg.words)
            elif seg.text.strip():
                tokens = seg.text.strip().split()
                if tokens:
                    step = max((seg.end - seg.start) / len(tokens), 0.05)
                    for idx, token in enumerate(tokens):
                        w_start = seg.start + idx * step
                        w_end = min(seg.end, w_start + step)
                        words.append(WordTimestamp(word=token, start=w_start, end=w_end))
        return sorted(words, key=lambda w: (w.start, w.end))


class VideoMetadata(BaseModel):
    """Metadados técnicos extraídos via ffprobe."""

    width: int
    height: int
    duration: float
    fps: float = 30.0
    has_audio: bool = True


class CutSegment(BaseModel):
    """Intervalo do vídeo original a ser MANTIDO na edição final (segundos)."""

    start: float = Field(ge=0.0, description="Tempo inicial em segundos no vídeo original.")
    end: float = Field(gt=0.0, description="Tempo final em segundos no vídeo original.")
    reason: str = Field(default="", description="Motivo breve do corte/manutenção.")
    zoom: float = Field(
        default=1.0,
        ge=1.0,
        le=1.25,
        description="Zoom específico deste trecho para hard cuts dinâmicos (ex: 1.05 a 1.15).",
    )
    camera_motion: Literal["none", "snap_zoom", "slow_push_in"] = Field(
        default="none",
        description=(
            "Movimento de câmera dinâmico aplicado ao segmento: "
            "none (estático), snap_zoom (alternância brusca 1.0 <-> 1.15 com easing bezier no corte), "
            "slow_push_in (zoom contínuo suave 1.0 -> 1.05 durante a fala/tomada de setup)."
        ),
    )


class SubtitleReplacement(BaseModel):
    """Correção ortográfica/gramatical de erro fonético do Whisper nas legendas."""

    wrong: str = Field(min_length=1, description="Palavra ou expressão errada presente na transcrição.")
    correct: str = Field(min_length=1, description="Forma ortográfica correta em português ou inglês.")


SubtitleStyle = Literal[
    "reels_yellow",
    "reels_white",
    "minimal_bottom",
    "word_by_word_thin",
    "above_video_centered",
    "none",
]
SubtitleTextCase = Literal["default", "uppercase", "lowercase", "sentence"]


class SubtitleConfig(BaseModel):
    """Configuração de legendas queimadas no vídeo."""

    enabled: bool = Field(default=True, description="Se true, queima legendas no vídeo.")
    style: SubtitleStyle = Field(
        default="reels_yellow",
        description=(
            "Estilo visual: minimal_bottom (16:9 sentence case discreta no terço inferior com sombra 35%), "
            "reels_yellow (9:16 bold centralizada com destaque de cor), "
            "reels_white (9:16 bold branca), "
            "word_by_word_thin (1 palavra por vez em fonte mais fina posicionada em 2/3 da tela), none."
        ),
    )
    font_name: str = Field(default="Montserrat", description="Nome da fonte para legenda (ex: Montserrat, Inter).")
    accent_color: AccentColor = Field(
        default="pink",
        description="Cor de destaque da palavra falada (pink=#FF6EC7, blue=#4CC9F0, orange=#FF9F43, purple=#B388FF, white=#FFFFFF, yellow=#FFE15D).",
    )
    text_case: SubtitleTextCase = Field(
        default="default",
        description=(
            "Caixa das letras na legenda: default (padrão do estilo), uppercase (TUDO MAIÚSCULO), "
            "lowercase (tudo minúsculo) ou sentence (mantém capitalização natural da transcrição)."
        ),
    )
    outline: bool = Field(
        default=False,
        description="Se false, renderiza legendas em cor sólida limpa sem contorno preto.",
    )
    highlight_active_word: bool = Field(
        default=True,
        description="Destaca a palavra falada no momento (estilo Reels/TikTok).",
    )
    max_words_per_line: int = Field(
        default=4,
        ge=1,
        le=12,
        description="Quantidade máxima de palavras exibidas simultaneamente.",
    )
    font_scale: float = Field(
        default=1.0,
        ge=0.7,
        le=1.6,
        description="Multiplicador de tamanho da legenda (1.0 = padrão, 1.25 = texto maior).",
    )


class SubtitleStyleOverride(BaseModel):
    """Sobrescreve o estilo/configuração de legenda apenas em um intervalo [start, end] da timeline pós-corte."""

    start: float = Field(ge=0.0, description="Início em segundos na timeline PÓS-CORTE.")
    end: float = Field(gt=0.0, description="Fim em segundos na timeline PÓS-CORTE.")
    style: SubtitleStyle = Field(
        description="Estilo de legenda ativo neste intervalo (ex: word_by_word_thin, reels_white, minimal_bottom, none)."
    )
    font_name: str | None = Field(default=None, description="Fonte opcional para este intervalo.")
    accent_color: AccentColor | None = Field(default=None, description="Cor de destaque opcional para este intervalo.")
    text_case: SubtitleTextCase | None = Field(
        default=None,
        description="Caixa do texto opcional neste intervalo: default, uppercase, lowercase ou sentence.",
    )
    outline: bool | None = Field(default=None)
    highlight_active_word: bool | None = Field(default=None)
    max_words_per_line: int | None = Field(default=None, ge=1, le=12)
    font_scale: float | None = Field(default=None, ge=0.7, le=1.6)


class FramingConfig(BaseModel):
    """Configuração de proporção e enquadramento."""

    aspect_ratio: Literal["original", "16:9", "9:16"] = Field(
        default="original",
        description="Proporção desejada: original, 16:9 (YouTube) ou 9:16 (Reels/TikTok).",
    )
    crop_mode: Literal["center", "left", "right"] = Field(
        default="center",
        description="Alinhamento horizontal do crop ao converter para vertical 9:16.",
    )
    zoom: float = Field(
        default=1.0,
        ge=1.0,
        le=1.8,
        description="Zoom global aplicado sobre o vídeo (1.0 = sem zoom).",
    )
    alternate_cut_zoom: bool = Field(
        default=False,
        description="Se true, alterna automaticamente zoom sutil (1.00 -> 1.07) entre cortes secos.",
    )


ColorGradePreset = Literal[
    "none",
    "clean_lofi",
    "warm_film",
    "cool_editorial",
    "vibrant_pop",
    "moody_contrast",
    "bw_editorial",
]


class ColorGradeConfig(BaseModel):
    """Color grading e textura analógica via Remotion/FFmpeg."""

    preset: ColorGradePreset = Field(
        default="none",
        description=(
            "Preset de cor: none (original), clean_lofi (contraste suave e orgânico), "
            "warm_film (tons quentes estilo Kodak), cool_editorial (azulado limpo moderno), "
            "vibrant_pop (cores vivas para Reels), moody_contrast (cinematográfico escuro) "
            "ou bw_editorial (preto e branco de alto contraste)."
        ),
    )
    film_grain_35mm: bool = Field(
        default=False,
        description="Adiciona camada sutil de ruído/grão analógico 35mm.",
    )


class AudioPolishConfig(BaseModel):
    """Tratamento de voz (calor nos graves/médios e volume linear)."""

    warm_voice_eq: bool = Field(
        default=False,
        description="Aplica EQ suave com calor nos graves/médios e presença limpa na voz.",
    )
    smooth_compressor: bool = Field(
        default=False,
        description="Aplica compressor suave + normalização para volume linear sem picos.",
    )


class TextOverlayCue(BaseModel):
    """Texto estilizado queimado em tela (capítulos, retrô pixel, ironias, hook headline ou timeskip)."""

    text: str = Field(min_length=1, max_length=140, description="Texto curto a exibir na tela.")
    kind: Literal[
        "chapter_handwritten",
        "irony_callout",
        "timeskip_text",
        "retro_pixel",
        "impact_word",
        "hook_headline",
    ] = Field(
        default="chapter_handwritten",
        description=(
            "chapter_handwritten (Caveat/Patrick Hand), "
            "irony_callout (Playfair Display Italic), "
            "timeskip_text (JetBrains Mono), "
            "retro_pixel (Press Start 2P ou VT323), "
            "impact_word (palavra/frase de impacto BEM GRANDE com animação pop-in sincronizada com SFX), "
            "hook_headline (título de gancho bold sans-serif limpo estilo Reels/TikTok)."
        ),
    )
    font_name: str | None = Field(
        default=None,
        description="Fonte exata opcional: 'Press Start 2P', 'VT323', 'Caveat', 'Patrick Hand', 'Playfair Display', 'JetBrains Mono', 'Montserrat', 'Inter'.",
    )
    outline: bool = Field(
        default=False,
        description="Se false, renderiza texto em cor sólida pura sem contorno preto nem sombra.",
    )
    start: float = Field(ge=0.0, description="Início em segundos na timeline PÓS-CORTE.")
    end: float = Field(gt=0.0, description="Fim em segundos na timeline PÓS-CORTE.")
    position: Literal["top", "top_left", "top_right", "center", "bottom"] = Field(default="top")
    accent_color: AccentColor = Field(
        default="blue",
        description="Cor de destaque da paleta do canal: blue, pink, orange, purple, white ou yellow.",
    )
    anchor_text: str | None = Field(
        default=None,
        max_length=80,
        description=(
            "Trecho exato (1 a 4 palavras) da transcrição falada no instante em que o texto deve aparecer, "
            "para sincronização ao milissegundo com a legenda colorida (em impact_word, usa o próprio text se omitido)."
        ),
    )


class IntroCardConfig(BaseModel):
    """Tela de abertura animada (caractere por caractere + som de digitação) antes do vídeo (16:9 YouTube)."""

    enabled: bool = Field(
        default=False,
        description="Se true, insere abertura animada de ~3s antes da fala (ideal para YouTube 16:9).",
    )
    style: Literal["terminal_dark", "terminal_light", "rpg_cream", "rpg_night"] = Field(
        default="terminal_dark",
        description="Fundo do card: terminal_dark, terminal_light, rpg_cream ou rpg_night.",
    )
    text: str = Field(
        default="",
        max_length=90,
        description="Título ou resumo curto digitado letra por letra na abertura (ex: '> engenharia mecatrônica & docência').",
    )
    sound_style: Literal["keyboard", "rpg_blip"] = Field(
        default="keyboard",
        description="Som sincronizado a cada letra digitada: keyboard (teclado mecânico) ou rpg_blip (diálogo 8-bit).",
    )
    duration: float = Field(
        default=3.2,
        ge=1.8,
        le=6.0,
        description="Duração total da janela de abertura sobre o início do vídeo em segundos.",
    )
    show_watermark: bool = Field(
        default=False,
        description="Se true, exibe a assinatura configurada em WATERMARK_TEXT com efeito sonoro sincronizado.",
    )
    watermark_sfx_asset_id: str | None = Field(
        default=None,
        description="ID opcional de SFX do catálogo tocado na entrada da assinatura (padrão: blip/chime retrô do catálogo).",
    )


class AudioAssetCue(BaseModel):
    """Inserção de efeito sonoro (SFX) ou trilha (BGM) na timeline PÓS-CORTE."""

    asset_id: str = Field(description="ID exato do insumo presente no catálogo de assets.")
    kind: Literal["sfx", "bgm"] = Field(default="sfx")
    start: float = Field(
        ge=0.0,
        description="Instante em segundos na timeline PÓS-CORTE onde o áudio inicia.",
    )
    end: float | None = Field(
        default=None,
        description="Instante final opcional em segundos na timeline PÓS-CORTE (útil para BGM).",
    )
    volume_db: float = Field(
        default=-6.0,
        ge=-40.0,
        le=6.0,
        description="Ajuste de volume em dB (ex: -6 para SFX, -22 para BGM Lo-Fi).",
    )
    fade_in: float = Field(default=0.0, ge=0.0, le=5.0)
    fade_out: float = Field(default=0.0, ge=0.0, le=5.0)


class VisualAssetCue(BaseModel):
    """Inserção de overlay flutuante (PiP, meme, vídeo/animação) ou imagem na timeline PÓS-CORTE."""

    asset_id: str = Field(description="ID exato do insumo presente no catálogo de assets.")
    kind: Literal["overlay", "image"] = Field(default="overlay")
    start: float = Field(
        ge=0.0,
        description="Instante em segundos na timeline PÓS-CORTE onde o visual aparece.",
    )
    end: float = Field(
        gt=0.0,
        description="Instante em segundos na timeline PÓS-CORTE onde o visual desaparece.",
    )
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
    ] = Field(
        default="center",
        description=(
            "Posicionamento do overlay/imagem na tela: fullscreen, center, top, bottom, "
            "logo acima ou abaixo do vídeo nas bordas coloridas (above_video, below_video), "
            "4 cantos Picture-in-Picture (pip_top_right, pip_top_left, pip_bottom_right, pip_bottom_left) "
            "ou laterais de colagem (side_left_upper, side_right_upper, side_left_lower, side_right_lower)."
        ),
    )
    scale_ratio: float = Field(
        default=0.45,
        ge=0.1,
        le=1.0,
        description="Largura relativa à tela quando position != fullscreen.",
    )
    x: float | None = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="Posição horizontal normalizada (0.0 esquerda a 1.0 direita) quando posicionado livremente no Preview.",
    )
    y: float | None = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="Posição vertical normalizada (0.0 topo a 1.0 base) quando posicionado livremente no Preview.",
    )
    opacity: float = Field(default=1.0, ge=0.1, le=1.0)
    chroma_key: str | None = Field(
        default=None,
        description="Cor hex opcional para remover fundo (ex: '0x00FF00' para verde ou '0x000000' para preto).",
    )
    border_style: Literal["none", "white_rounded", "glass", "collage_sticker"] = Field(
        default="none",
        description=(
            "Moldura do overlay flutuante (quando position != fullscreen): "
            "none (padrão: cantos retos sem borda branca), collage_sticker (pop elástico com sombra suave sem borda), "
            "white_rounded (cantos arredondados + borda branca 2px — use apenas se o usuário pedir), glass."
        ),
    )
    animate_pop: bool = Field(
        default=True,
        description="Se true, entra com animação pop suave via spring (scale 0 -> 1).",
    )
    anchor_text: str | None = Field(
        default=None,
        max_length=80,
        description=(
            "Trecho exato (1 a 4 palavras) da transcrição falada no instante em que o PiP/meme deve entrar, "
            "para sincronização exata com a legenda colorida."
        ),
    )


class MediaGridCue(BaseModel):
    """Grade centralizada de imagens, GIFs ou vídeos com bordas entre as células (ex: 3x1, 1x3, 2x2, 3x3)."""

    asset_ids: list[str] = Field(
        min_length=1,
        max_length=9,
        description="Lista ordenada de IDs exatos do catálogo (imagens, GIFs ou vídeos) para preencher as células da grade.",
    )
    columns: int = Field(
        default=3,
        ge=1,
        le=3,
        description="Número de colunas da grade (1 a 3: ex. 3 para 3x1 ou 3x3, 1 para 1x3, 2 para 2x2).",
    )
    rows: int = Field(
        default=1,
        ge=1,
        le=3,
        description="Número de linhas da grade (1 a 3: ex. 1 para 3x1, 3 para 1x3 ou 3x3, 2 para 2x2).",
    )
    start: float = Field(ge=0.0, description="Início em segundos na timeline PÓS-CORTE.")
    end: float = Field(gt=0.0, description="Fim em segundos na timeline PÓS-CORTE.")
    position: Literal["center", "top", "bottom", "above_video", "below_video"] = Field(
        default="center",
        description="Posição da grade na tela: center (padrão), top, bottom, above_video ou below_video.",
    )
    scale_ratio: float = Field(
        default=0.84,
        ge=0.35,
        le=0.96,
        description="Largura máxima relativa da grade na tela (padrão: 0.84).",
    )
    gap: int = Field(
        default=12,
        ge=0,
        le=32,
        description="Espaçamento em pixels entre as células da grade.",
    )
    border_style: Literal["none", "white_rounded", "dark_rounded"] = Field(
        default="none",
        description="Borda em cada célula: none (padrão: cantos retos sem borda), white_rounded ou dark_rounded (use apenas se o usuário pedir).",
    )
    stagger_pop: bool = Field(
        default=True,
        description="Se true, cada célula surge com animação pop em cascata via spring.",
    )
    anchor_text: str | None = Field(
        default=None,
        max_length=80,
        description="Trecho exato (1 a 4 palavras) da fala no instante em que a grade deve aparecer.",
    )


class CameraEffectCue(BaseModel):
    """Efeito de câmera pontual na timeline PÓS-CORTE (Snap Zoom / Slow Push-in) sem precisar cortar o vídeo."""

    kind: Literal["snap_zoom", "slow_push_in"] = Field(
        description=(
            "Tipo de movimento de câmera: "
            "snap_zoom (punch-in brusco scale 1.0 -> 1.15 -> 1.0 via bezier) ou "
            "slow_push_in (zoom contínuo suave 1.0 -> 1.05 durante falas ou setups)."
        )
    )
    start: float = Field(ge=0.0, description="Início em segundos na timeline PÓS-CORTE.")
    end: float = Field(gt=0.0, description="Fim em segundos na timeline PÓS-CORTE.")
    target_scale: float | None = Field(
        default=None,
        ge=1.02,
        le=1.3,
        description="Escala alvo opcional (padrão: 1.15 para snap_zoom, 1.05 para slow_push_in).",
    )
    anchor_text: str | None = Field(
        default=None,
        max_length=80,
        description=(
            "Trecho exato (1 a 4 palavras) da transcrição falada no instante em que o efeito de câmera deve disparar."
        ),
    )


class RetroWindowCue(BaseModel):
    """Caixa de diálogo retrô estilo Windows 95/98, macOS clássico ou CLI com digitação frame a frame."""

    style: Literal["win95", "macos_classic", "retro_cli"] = Field(
        default="win95",
        description="Estilo visual da janela retrô: win95 (Windows 95/98), macos_classic (Mac OS clássico) ou retro_cli (terminal retrô).",
    )
    title: str = Field(
        default="system_alert.exe",
        min_length=1,
        max_length=48,
        description="Título exibido na barra superior da janela (ex: 'erro_critico.exe', 'System Notice', 'dev@setup').",
    )
    text: str = Field(
        min_length=1,
        max_length=160,
        description="Mensagem digitada caractere por caractere (slice frame a frame) dentro da janela.",
    )
    start: float = Field(ge=0.0, description="Início em segundos na timeline PÓS-CORTE.")
    end: float = Field(gt=0.0, description="Fim em segundos na timeline PÓS-CORTE.")
    position: Literal["top", "top_left", "top_right", "center", "bottom_left", "bottom_right"] = Field(
        default="top_right",
        description="Posição da janela na tela (evite cobrir legendas no rodapé central).",
    )
    icon: Literal["info", "warning", "error", "terminal", "none"] = Field(
        default="info",
        description="Ícone exibido ao lado da mensagem retrô.",
    )
    accent_color: AccentColor = Field(default="blue")
    scale: float = Field(default=1.0, ge=0.5, le=1.6)
    anchor_text: str | None = Field(
        default=None,
        max_length=80,
        description=(
            "Trecho exato (1 a 4 palavras) da transcrição falada no instante em que a janela retrô deve aparecer."
        ),
    )


class MotionGraphicCue(BaseModel):
    """Elemento gráfico vetorial animado em React/SVG (doodles, stickers pixel art, timeskips)."""

    kind: Literal[
        "doodle_arrow_curved",
        "doodle_circle_highlight",
        "doodle_underline",
        "doodle_sparkles",
        "sticker_pixel_heart",
        "sticker_pixel_coffee",
        "sticker_pixel_star",
        "timeskip_terminal",
        "timeskip_rpg",
    ] = Field(
        description=(
            "Gráfico animado nativo do Remotion: "
            "doodles desenhados à mão (doodle_arrow_curved, doodle_circle_highlight, doodle_underline, doodle_sparkles), "
            "stickers pixel art (sticker_pixel_heart, sticker_pixel_coffee, sticker_pixel_star) "
            "ou telas de transição timeskip (timeskip_terminal, timeskip_rpg)."
        )
    )
    start: float = Field(ge=0.0, description="Início em segundos na timeline PÓS-CORTE.")
    end: float = Field(gt=0.0, description="Fim em segundos na timeline PÓS-CORTE.")
    position: Literal["top", "top_left", "top_right", "center", "bottom_left", "bottom_right"] = Field(
        default="top_right",
        description="Posição na tela (evite cobrir legendas no rodapé central).",
    )
    accent_color: AccentColor = Field(default="blue")
    scale: float = Field(default=1.0, ge=0.4, le=2.0)
    text: str | None = Field(
        default=None,
        max_length=90,
        description="Texto curto opcional (usado em timeskip_terminal e timeskip_rpg, ex: '2 horas depois...').",
    )


class FramedCardLayoutConfig(BaseModel):
    """Layout de card de vídeo centralizado sobre fundo sólido vibrante com título superior e frase/legenda inferior."""

    enabled: bool = Field(
        default=False,
        description=(
            "Se true, exibe o vídeo recortado em um card flutuante centralizado (75% a 85% da largura) "
            "sobre um fundo colorido sólido de alta saturação (ideal para Reels/TikTok 9:16)."
        ),
    )
    background_preset: FramedCardBackdropPreset = Field(
        default="hot_pink",
        description=(
            "Cor chapada vibrante do fundo: hot_pink (#FF007F), magenta (#E1007A), electric_purple (#7B2CBF), "
            "cobalt_blue (#2563EB), sun_orange (#FF5E1A), acid_yellow (#FFE15D), cream (#FAF5EE) ou charcoal (#141418)."
        ),
    )
    background_hex: str | None = Field(
        default=None,
        description="Cor hexadecimal customizada opcional (ex: '#FF007F') que sobrescreve background_preset.",
    )
    card_aspect: Literal["portrait_card", "widescreen_16x9", "bottom_3x4"] = Field(
        default="portrait_card",
        description=(
            "Proporção da janela de vídeo dentro do fundo colorido: "
            "portrait_card (card flutuante recortado centralizado com respiro nos 4 lados), "
            "widescreen_16x9 (faixa horizontal 16:9 centralizada dentro do 9:16 com bordas coloridas em cima e embaixo) ou "
            "bottom_3x4 (vídeo 3:4 encostado na borda inferior da tela, com amplo espaço colorido acima e pequenas margens laterais)."
        ),
    )
    card_width_ratio: float = Field(
        default=0.78,
        ge=0.65,
        le=1.0,
        description="Largura relativa do card de vídeo na tela (0.75 a 0.85 para portrait_card; 0.92 a 1.0 para widescreen_16x9).",
    )
    card_radius: int = Field(
        default=0,
        ge=0,
        le=48,
        description="Raio de arredondamento das bordas do card de vídeo em pixels (padrão: 0 = cantos retos; use 18–24 apenas se o usuário pedir arredondado).",
    )
    top_headline: str = Field(
        default="",
        max_length=120,
        description="Título de gancho em tipografia bold sans-serif acima do card de vídeo.",
    )
    bottom_tagline: str = Field(
        default="",
        max_length=120,
        description=(
            "Frase de impacto fixa opcional abaixo do card de vídeo "
            "(deixe vazio quando quiser apenas as legendas dinâmicas nessa área)."
        ),
    )
    text_color: Literal["white", "black"] = Field(
        default="white",
        description="Cor do texto superior/inferior em alto contraste (white ou black).",
    )
    font_name: str = Field(
        default="Inter",
        description="Fonte bold sans-serif para os textos do card (ex: Inter ou Montserrat).",
    )

    def resolved_background_color(self) -> str:
        """Retorna a cor hexadecimal final do fundo (priorizando background_hex válido)."""
        if self.background_hex:
            candidate = self.background_hex.strip()
            if _HEX_COLOR_RE.match(candidate):
                return candidate.upper()
        return FRAMED_CARD_BACKDROP_HEX.get(self.background_preset, "#FF007F")


class FramedCardOverride(BaseModel):
    """Sobrescreve o layout de card/faixa colorida em um intervalo [start, end] da timeline pós-corte."""

    start: float = Field(ge=0.0, description="Início em segundos na timeline PÓS-CORTE.")
    end: float = Field(gt=0.0, description="Fim em segundos na timeline PÓS-CORTE.")
    enabled: bool = Field(
        default=True,
        description="Se true, ativa o card/faixa colorida neste intervalo; se false, exibe vídeo em tela cheia.",
    )
    card_aspect: Literal["portrait_card", "widescreen_16x9", "bottom_3x4"] | None = Field(
        default=None,
        description="Proporção opcional neste intervalo: portrait_card (card flutuante), widescreen_16x9 (faixa 16:9) ou bottom_3x4 (3:4 encostado na base).",
    )
    background_preset: FramedCardBackdropPreset | None = Field(default=None)
    background_hex: str | None = Field(default=None)
    card_width_ratio: float | None = Field(default=None, ge=0.65, le=1.0)
    card_radius: int | None = Field(default=None, ge=0, le=48)
    top_headline: str | None = Field(default=None, max_length=120)
    bottom_tagline: str | None = Field(default=None, max_length=120)
    text_color: Literal["white", "black"] | None = Field(default=None)
    font_name: str | None = Field(default=None)

    def resolved_background_color(self) -> str | None:
        if self.background_hex:
            candidate = self.background_hex.strip()
            if _HEX_COLOR_RE.match(candidate):
                return candidate.upper()
        if self.background_preset:
            return FRAMED_CARD_BACKDROP_HEX.get(self.background_preset)
        return None


class EditPlan(BaseModel):
    """Plano determinístico de edição retornado pelo Gemini 2.5 Flash."""

    summary_pt: str = Field(
        description="Resumo claro em português das decisões tomadas para exibir ao usuário."
    )
    segments: list[CutSegment] = Field(
        min_length=1,
        description="Lista ordenada de trechos do vídeo ORIGINAL a manter.",
    )
    subtitles: SubtitleConfig = Field(default_factory=SubtitleConfig)
    subtitle_overrides: list[SubtitleStyleOverride] = Field(
        default_factory=list,
        description=(
            "Trocas temporizadas de estilo de legenda por intervalo na timeline pós-corte "
            "(ex: estilo Y de 30s a 60s, voltando automaticamente para `subtitles` fora do intervalo)."
        ),
    )
    framing: FramingConfig = Field(default_factory=FramingConfig)
    framed_card: FramedCardLayoutConfig = Field(
        default_factory=FramedCardLayoutConfig,
        description="Layout opcional de card de vídeo centralizado sobre fundo sólido vibrante com headline superior e tagline inferior.",
    )
    framed_card_overrides: list[FramedCardOverride] = Field(
        default_factory=list,
        description=(
            "Trocas temporizadas do layout de card/faixa por trecho na timeline pós-corte "
            "(ex: portrait_card de 0s a 30s, widescreen_16x9 de 31s a 60s, voltando ao layout base fora dos intervalos)."
        ),
    )
    color_grade: ColorGradeConfig = Field(default_factory=ColorGradeConfig)
    audio_polish: AudioPolishConfig = Field(default_factory=AudioPolishConfig)
    intro_card: IntroCardConfig = Field(default_factory=IntroCardConfig)
    subtitle_replacements: list[SubtitleReplacement] = Field(
        default_factory=list,
        description="Lista de correções ortográficas para erros fonéticos do Whisper (PT/EN).",
    )
    text_overlays: list[TextOverlayCue] = Field(default_factory=list)
    motion_cues: list[MotionGraphicCue] = Field(default_factory=list)
    camera_cues: list[CameraEffectCue] = Field(
        default_factory=list,
        description="Efeitos pontuais de câmera (snap_zoom / slow_push_in) na timeline pós-corte.",
    )
    retro_windows: list[RetroWindowCue] = Field(
        default_factory=list,
        description="Janelas retrô flutuantes (Windows 95/98, macOS clássico ou CLI) com digitação frame a frame.",
    )
    audio_cues: list[AudioAssetCue] = Field(default_factory=list)
    visual_cues: list[VisualAssetCue] = Field(default_factory=list)
    media_grids: list[MediaGridCue] = Field(
        default_factory=list,
        description="Grades centralizadas de imagens/GIFs/vídeos (3x1, 1x3, 2x2, 3x3, etc.) com bordas entre as células.",
    )

    @field_validator("segments")
    @classmethod
    def _validate_non_empty(cls, value: list[CutSegment]) -> list[CutSegment]:
        if not value:
            raise ValueError("EditPlan precisa conter ao menos um segmento válido.")
        return value

    def _sanitize_segments(self, video_duration: float) -> list[CutSegment]:
        cleaned: list[CutSegment] = []
        for seg in sorted(self.segments, key=lambda s: (s.start, s.end)):
            start = max(0.0, min(seg.start, video_duration))
            end = max(0.0, min(seg.end, video_duration))
            if end - start < 0.15:
                continue
            if cleaned and start < cleaned[-1].end:
                if end > cleaned[-1].end:
                    cleaned[-1] = cleaned[-1].model_copy(
                        update={"end": end, "reason": cleaned[-1].reason or seg.reason}
                    )
                continue
            cleaned.append(
                CutSegment(
                    start=round(start, 3),
                    end=round(end, 3),
                    reason=seg.reason,
                    zoom=round(min(max(seg.zoom, 1.0), 1.25), 3),
                    camera_motion=seg.camera_motion,
                )
            )
        return cleaned or [CutSegment(start=0.0, end=round(video_duration, 3), reason="Vídeo completo")]

    def _sanitize_media_cues(
        self, edited_duration: float, valid_asset_ids: set[str] | None
    ) -> tuple[list[AudioAssetCue], list[VisualAssetCue], list[MediaGridCue]]:
        audio_cues: list[AudioAssetCue] = []
        for cue in self.audio_cues:
            if valid_asset_ids is not None and cue.asset_id not in valid_asset_ids:
                continue
            if cue.start >= edited_duration:
                continue
            cue_end = min(cue.end, edited_duration) if cue.end is not None else None
            if cue_end is not None and cue_end <= cue.start:
                continue
            audio_cues.append(cue.model_copy(update={"end": cue_end}))

        visual_cues: list[VisualAssetCue] = []
        for cue in self.visual_cues:
            if valid_asset_ids is not None and cue.asset_id not in valid_asset_ids:
                continue
            start, end = max(0.0, min(cue.start, edited_duration)), max(0.0, min(cue.end, edited_duration))
            if end - start < 0.15:
                continue
            visual_cues.append(cue.model_copy(update={"start": round(start, 3), "end": round(end, 3)}))

        media_grids: list[MediaGridCue] = []
        for grid in self.media_grids:
            kept_ids = [aid for aid in grid.asset_ids if valid_asset_ids is None or aid in valid_asset_ids]
            start, end = max(0.0, min(grid.start, edited_duration)), max(0.0, min(grid.end, edited_duration))
            if not kept_ids or end - start < 0.2:
                continue
            cols, rows = min(max(grid.columns, 1), 3), min(max(grid.rows, 1), 3)
            media_grids.append(
                grid.model_copy(
                    update={
                        "asset_ids": kept_ids[: min(9, cols * rows)],
                        "columns": cols,
                        "rows": rows,
                        "start": round(start, 3),
                        "end": round(end, 3),
                        "scale_ratio": round(min(max(grid.scale_ratio, 0.35), 0.96), 3),
                        "gap": min(max(grid.gap, 0), 32),
                    }
                )
            )
        return audio_cues, visual_cues, media_grids

    def _sanitize_overlay_cues(
        self, edited_duration: float
    ) -> tuple[list[TextOverlayCue], list[MotionGraphicCue], list[CameraEffectCue], list[RetroWindowCue]]:
        text_overlays: list[TextOverlayCue] = []
        for ov in self.text_overlays:
            start, end = max(0.0, min(ov.start, edited_duration)), max(0.0, min(ov.end, edited_duration))
            if end - start < 0.2 or not ov.text.strip():
                continue
            text_overlays.append(
                ov.model_copy(
                    update={
                        "start": round(start, 3),
                        "end": round(end, 3),
                        "text": ov.text.strip(),
                        "font_name": _sanitize_font_name(ov.font_name),
                    }
                )
            )

        motion_cues: list[MotionGraphicCue] = []
        for mc in self.motion_cues:
            start, end = max(0.0, min(mc.start, edited_duration)), max(0.0, min(mc.end, edited_duration))
            if end - start < 0.2:
                continue
            motion_cues.append(
                mc.model_copy(
                    update={"start": round(start, 3), "end": round(end, 3), "text": mc.text.strip() if mc.text else None}
                )
            )

        camera_cues: list[CameraEffectCue] = []
        for cc in self.camera_cues:
            start, end = max(0.0, min(cc.start, edited_duration)), max(0.0, min(cc.end, edited_duration))
            if end - start < 0.2:
                continue
            target_scale = cc.target_scale if cc.target_scale is not None else (1.15 if cc.kind == "snap_zoom" else 1.05)
            camera_cues.append(
                cc.model_copy(
                    update={
                        "start": round(start, 3),
                        "end": round(end, 3),
                        "target_scale": round(min(max(target_scale, 1.02), 1.3), 3),
                    }
                )
            )

        retro_windows: list[RetroWindowCue] = []
        for rw in self.retro_windows:
            start, end = max(0.0, min(rw.start, edited_duration)), max(0.0, min(rw.end, edited_duration))
            if end - start < 0.3 or not rw.text.strip():
                continue
            retro_windows.append(
                rw.model_copy(
                    update={
                        "start": round(start, 3),
                        "end": round(end, 3),
                        "title": rw.title.strip() or "system_alert.exe",
                        "text": rw.text.strip(),
                    }
                )
            )
        return text_overlays, motion_cues, camera_cues, retro_windows

    def _sanitize_subtitles(self, edited_duration: float) -> tuple[SubtitleConfig, list[SubtitleStyleOverride]]:
        subtitles = self.subtitles.model_copy(
            update={
                "enabled": False if self.subtitles.style == "none" else self.subtitles.enabled,
                "font_name": _sanitize_font_name(self.subtitles.font_name, fallback="Montserrat") or "Montserrat",
            }
        )
        overrides: list[SubtitleStyleOverride] = []
        for ov in sorted(self.subtitle_overrides, key=lambda o: (o.start, o.end)):
            start, end = max(0.0, min(ov.start, edited_duration)), max(0.0, min(ov.end, edited_duration))
            if end - start < 0.2:
                continue
            overrides.append(
                ov.model_copy(
                    update={"start": round(start, 3), "end": round(end, 3), "font_name": _sanitize_font_name(ov.font_name)}
                )
            )
        return subtitles, overrides

    def _sanitize_framed_cards(self, edited_duration: float) -> tuple[FramedCardLayoutConfig, list[FramedCardOverride]]:
        framed_card = self.framed_card.model_copy(
            update={
                "background_hex": _sanitize_hex_color(self.framed_card.background_hex),
                "card_width_ratio": round(min(max(self.framed_card.card_width_ratio, 0.65), 1.0), 3),
                "card_radius": min(max(self.framed_card.card_radius, 0), 48),
                "top_headline": self.framed_card.top_headline.strip(),
                "bottom_tagline": self.framed_card.bottom_tagline.strip(),
                "font_name": _sanitize_font_name(self.framed_card.font_name, fallback="Inter") or "Inter",
            }
        )
        overrides: list[FramedCardOverride] = []
        for fco in sorted(self.framed_card_overrides, key=lambda o: (o.start, o.end)):
            start, end = max(0.0, min(fco.start, edited_duration)), max(0.0, min(fco.end, edited_duration))
            if end - start < 0.2:
                continue
            overrides.append(
                fco.model_copy(
                    update={
                        "start": round(start, 3),
                        "end": round(end, 3),
                        "background_hex": _sanitize_hex_color(fco.background_hex),
                        "card_width_ratio": (
                            round(min(max(fco.card_width_ratio, 0.65), 1.0), 3)
                            if fco.card_width_ratio is not None
                            else None
                        ),
                        "card_radius": min(max(fco.card_radius, 0), 48) if fco.card_radius is not None else None,
                        "top_headline": fco.top_headline.strip() if fco.top_headline is not None else None,
                        "bottom_tagline": fco.bottom_tagline.strip() if fco.bottom_tagline is not None else None,
                        "font_name": _sanitize_font_name(fco.font_name),
                    }
                )
            )
        return framed_card, overrides

    def sanitized(self, video_duration: float, valid_asset_ids: set[str] | None = None) -> EditPlan:
        """Normaliza e sanitiza intervalos para evitar erros de FFmpeg/Remotion."""
        cleaned = self._sanitize_segments(video_duration)
        edited_duration = sum(s.end - s.start for s in cleaned)

        audio_cues, visual_cues, media_grids = self._sanitize_media_cues(edited_duration, valid_asset_ids)
        text_overlays, motion_cues, camera_cues, retro_windows = self._sanitize_overlay_cues(edited_duration)
        subtitles, subtitle_overrides = self._sanitize_subtitles(edited_duration)
        framed_card, framed_card_overrides = self._sanitize_framed_cards(edited_duration)

        return self.model_copy(
            update={
                "segments": cleaned,
                "subtitles": subtitles,
                "subtitle_overrides": subtitle_overrides,
                "framing": self.framing.model_copy(update={"zoom": round(self.framing.zoom, 3)}),
                "framed_card": framed_card,
                "framed_card_overrides": framed_card_overrides,
                "text_overlays": text_overlays,
                "motion_cues": motion_cues,
                "camera_cues": camera_cues,
                "retro_windows": retro_windows,
                "audio_cues": audio_cues,
                "visual_cues": visual_cues,
                "media_grids": media_grids,
            }
        )

    @property
    def edited_duration(self) -> float:
        return round(sum(max(0.0, s.end - s.start) for s in self.segments), 3)


class AssetItem(BaseModel):
    """Insumo de edição indexado localmente (SFX, overlay, imagem, fonte)."""

    asset_id: str
    name: str
    category: Literal["sfx", "bgm", "overlay", "image", "font"]
    local_path: str
    folder_name: str = ""
    duration: float | None = None
    drive_file_id: str | None = None


class ProjectState(BaseModel):
    """Estado persistido de um projeto em andamento para suportar ajustes iterativos."""

    project_id: str
    user_id: int
    raw_video_path: str
    metadata: VideoMetadata
    transcript: Transcript
    current_plan: EditPlan | None = None
    latest_preview_path: str | None = None
    proxy_video_path: str | None = None
    instruction_history: list[str] = Field(default_factory=list)

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.model_dump_json(indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> ProjectState:
        return cls.model_validate_json(path.read_text(encoding="utf-8"))
