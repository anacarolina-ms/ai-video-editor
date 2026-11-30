"""Schemas Pydantic compartilhados entre transcrição, Gemini AI Director, legendas e FFmpeg."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator

AccentColor = Literal["blue", "pink", "orange", "purple", "white", "yellow"]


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


class SubtitleConfig(BaseModel):
    """Configuração de legendas queimadas no vídeo."""

    enabled: bool = Field(default=True, description="Se true, queima legendas no vídeo.")
    style: Literal["reels_yellow", "reels_white", "minimal_bottom", "none"] = Field(
        default="reels_yellow",
        description=(
            "Estilo visual: minimal_bottom (16:9 sentence case discreta no terço inferior com sombra 35%), "
            "reels_yellow (9:16 bold centralizada com destaque de cor), "
            "reels_white (9:16 bold branca com contorno preto 2-3px), none."
        ),
    )
    font_name: str = Field(default="Montserrat", description="Nome da fonte para legenda .ass (ex: Montserrat, Inter).")
    accent_color: AccentColor = Field(
        default="pink",
        description="Cor de destaque da palavra falada (pink=#FF6EC7, blue=#4CC9F0, orange=#FF9F43, purple=#B388FF, white=#FFFFFF, yellow=#FFE15D).",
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


class ColorGradeConfig(BaseModel):
    """Color grading e textura analógica via FFmpeg."""

    preset: Literal["none", "clean_lofi"] = Field(
        default="none",
        description="clean_lofi aplica contraste médio suave, pretos levantados (faded blacks) e estética orgânica.",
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
    """Texto estilizado queimado em tela (capítulos, retrô pixel, ironias ou timeskip)."""

    text: str = Field(min_length=1, max_length=140, description="Texto curto a exibir na tela.")
    kind: Literal["chapter_handwritten", "irony_callout", "timeskip_text", "retro_pixel", "impact_word"] = Field(
        default="chapter_handwritten",
        description=(
            "chapter_handwritten (Caveat/Patrick Hand), "
            "irony_callout (Playfair Display Italic), "
            "timeskip_text (JetBrains Mono), "
            "retro_pixel (Press Start 2P ou VT323), "
            "impact_word (palavra/frase de impacto BEM GRANDE com animação pop-in sincronizada com SFX)."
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
        default=True,
        description="Se true, exibe a assinatura configurada em WATERMARK_TEXT no canto esquerdo por ~3s após a intro.",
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
        "pip_top_right",
        "pip_top_left",
        "pip_bottom_right",
        "pip_bottom_left",
    ] = Field(
        default="center",
        description=(
            "Posicionamento do overlay/imagem na tela: fullscreen, center, top, bottom "
            "ou cantos Picture-in-Picture (pip_top_right, pip_top_left, pip_bottom_right, pip_bottom_left)."
        ),
    )
    scale_ratio: float = Field(
        default=0.45,
        ge=0.1,
        le=1.0,
        description="Largura relativa à tela quando position != fullscreen.",
    )
    opacity: float = Field(default=1.0, ge=0.1, le=1.0)
    chroma_key: str | None = Field(
        default=None,
        description="Cor hex opcional para remover fundo (ex: '0x00FF00' para verde ou '0x000000' para preto).",
    )
    border_style: Literal["none", "white_rounded", "glass"] = Field(
        default="white_rounded",
        description=(
            "Moldura do overlay flutuante (quando position != fullscreen): "
            "white_rounded (cantos arredondados rounded-xl + borda branca 2px), glass ou none."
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
    framing: FramingConfig = Field(default_factory=FramingConfig)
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

    @field_validator("segments")
    @classmethod
    def _validate_non_empty(cls, value: list[CutSegment]) -> list[CutSegment]:
        if not value:
            raise ValueError("EditPlan precisa conter ao menos um segmento válido.")
        return value

    def sanitized(self, video_duration: float, valid_asset_ids: set[str] | None = None) -> EditPlan:
        """Normaliza e sanitiza intervalos para evitar erros de FFmpeg."""
        cleaned: list[CutSegment] = []
        ordered = sorted(self.segments, key=lambda s: (s.start, s.end))
        for seg in ordered:
            start = max(0.0, min(seg.start, video_duration))
            end = max(0.0, min(seg.end, video_duration))
            if end - start < 0.15:
                continue
            if cleaned and start < cleaned[-1].end:
                if end > cleaned[-1].end:
                    cleaned[-1] = CutSegment(
                        start=cleaned[-1].start,
                        end=end,
                        reason=cleaned[-1].reason or seg.reason,
                        zoom=cleaned[-1].zoom,
                        camera_motion=cleaned[-1].camera_motion,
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

        if not cleaned:
            cleaned = [CutSegment(start=0.0, end=round(video_duration, 3), reason="Vídeo completo")]

        edited_duration = sum(s.end - s.start for s in cleaned)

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
            start = max(0.0, min(cue.start, edited_duration))
            end = max(0.0, min(cue.end, edited_duration))
            if end - start < 0.15:
                continue
            visual_cues.append(cue.model_copy(update={"start": round(start, 3), "end": round(end, 3)}))

        text_overlays: list[TextOverlayCue] = []
        for overlay in self.text_overlays:
            start = max(0.0, min(overlay.start, edited_duration))
            end = max(0.0, min(overlay.end, edited_duration))
            if end - start < 0.2 or not overlay.text.strip():
                continue
            text_overlays.append(
                overlay.model_copy(update={"start": round(start, 3), "end": round(end, 3), "text": overlay.text.strip()})
            )

        motion_cues: list[MotionGraphicCue] = []
        for mc in self.motion_cues:
            start = max(0.0, min(mc.start, edited_duration))
            end = max(0.0, min(mc.end, edited_duration))
            if end - start < 0.2:
                continue
            motion_cues.append(
                mc.model_copy(
                    update={
                        "start": round(start, 3),
                        "end": round(end, 3),
                        "text": mc.text.strip() if mc.text else None,
                    }
                )
            )

        camera_cues: list[CameraEffectCue] = []
        for cc in self.camera_cues:
            start = max(0.0, min(cc.start, edited_duration))
            end = max(0.0, min(cc.end, edited_duration))
            if end - start < 0.2:
                continue
            default_scale = 1.15 if cc.kind == "snap_zoom" else 1.05
            target_scale = cc.target_scale if cc.target_scale is not None else default_scale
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
            start = max(0.0, min(rw.start, edited_duration))
            end = max(0.0, min(rw.end, edited_duration))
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

        subtitles = self.subtitles
        if subtitles.style == "none":
            subtitles = subtitles.model_copy(update={"enabled": False})

        return self.model_copy(
            update={
                "segments": cleaned,
                "subtitles": subtitles,
                "framing": self.framing.model_copy(update={"zoom": round(self.framing.zoom, 3)}),
                "text_overlays": text_overlays,
                "motion_cues": motion_cues,
                "camera_cues": camera_cues,
                "retro_windows": retro_windows,
                "audio_cues": audio_cues,
                "visual_cues": visual_cues,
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
    instruction_history: list[str] = Field(default_factory=list)

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.model_dump_json(indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> ProjectState:
        return cls.model_validate_json(path.read_text(encoding="utf-8"))
