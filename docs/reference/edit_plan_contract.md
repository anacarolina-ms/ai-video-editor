# Biblioteca & Contrato JSON do `EditPlan`

> **Fonte única de verdade:** [`models.py`](../../models.py)  
> **Schema ao vivo via API:** `GET /api/schema/edit-plan` (com `python web_api.py` rodando)

Este guia documenta **todos os campos, tipos, valores aceitos e exemplos** do objeto `EditPlan`, que controla tanto o preview ao vivo no **Web Studio (`@remotion/player`)** quanto o **render 4K (Remotion)** e os **exporters (`CapCutLocalDraft`, `CleanBundle`, `CapCutCloud`)**.

> **Atenção às duas linhas do tempo:**
> - **`segments`** usa timestamps da **timeline ORIGINAL** (vídeo bruto).
> - Todos os demais cues (`subtitle_overrides`, `framed_card_overrides`, `text_overlays`, `motion_cues`, `camera_cues`, `retro_windows`, `audio_cues`, `visual_cues`, `media_grids`) usam timestamps da **timeline PÓS-CORTE** (após aplicar `segments`).

---

## 1. Estrutura Raiz (`EditPlan`)

| Campo | Tipo | Padrão | Descrição |
| --- | --- | --- | --- |
| `summary_pt` | `string` *(obrigatório)* | — | Resumo em português das decisões tomadas na edição. |
| `segments` | `CutSegment[]` *(min 1)* | — | Trechos do vídeo **original** a manter na edição final. |
| `subtitles` | `SubtitleConfig` | `{ enabled: true, style: "reels_yellow", ... }` | Configuração global de legendas queimadas/exportadas. |
| `subtitle_replacements` | `SubtitleReplacement[]` | `[]` | Correções ortográficas/fonéticas de erros do Whisper (ex: `"Isara"` → `"Iara"`). |
| `subtitle_overrides` | `SubtitleStyleOverride[]` | `[]` | Troca o estilo de legenda apenas em intervalos específicos pós-corte. |
| `framing` | `FramingConfig` | `{ aspect_ratio: "original", ... }` | Proporção, crop e zoom global. |
| `framed_card` | `FramedCardLayoutConfig` | `{ enabled: false, ... }` | Layout de vídeo dentro de card/faixa sobre fundo colorido sólido. |
| `framed_card_overrides` | `FramedCardOverride[]` | `[]` | Ativa/altera o layout de card apenas em trechos específicos pós-corte. |
| `color_grade` | `ColorGradeConfig` | `{ preset: "none", film_grain_35mm: false }` | Color grading e grão analógico 35mm. |
| `audio_polish` | `AudioPolishConfig` | `{ warm_voice_eq: false, smooth_compressor: false }` | Tratamento de voz (EQ quente + compressor/loudnorm). |
| `intro_card` | `IntroCardConfig` | `{ enabled: false, ... }` | Tela de abertura animada com digitação letra por letra. |
| `text_overlays` | `TextOverlayCue[]` | `[]` | Textos estilizados em tela (capítulos, impacto, hook, pixel, etc.). |
| `motion_cues` | `MotionGraphicCue[]` | `[]` | Gráficos vetoriais animados em React/SVG (doodles, stickers, timeskips). |
| `camera_cues` | `CameraEffectCue[]` | `[]` | Movimentos pontuais de câmera (`snap_zoom`, `slow_push_in`). |
| `retro_windows` | `RetroWindowCue[]` | `[]` | Janelas retrô flutuantes (Windows 95, macOS clássico, CLI). |
| `audio_cues` | `AudioAssetCue[]` | `[]` | Efeitos sonoros (`sfx`) e trilha musical (`bgm`) do catálogo. |
| `visual_cues` | `VisualAssetCue[]` | `[]` | Overlays flutuantes (PiP, memes, GIFs, imagens, vídeos) do catálogo. |
| `media_grids` | `MediaGridCue[]` | `[]` | Grades de mídia (`3x1`, `1x3`, `2x2`, `3x3`) com pop em cascata. |

---

## 2. Paletas e Constantes Compartilhadas

### `AccentColor`
Valores aceitos: `"soft_pink"` (`#E89EB8`), `"lime"` (`#89F336`), `"olive"` (`#3D4127`), `"white"` (`#FFFFFF`), `"pink"` (`#FF6EC7`), `"blue"` (`#4CC9F0`), `"orange"` (`#FF9F43`), `"purple"` (`#B388FF`), `"yellow"` (`#FFE15D`).

### `FramedCardBackdropPreset`
| Preset | Hex |
| --- | --- |
| `"soft_pink"` | `#E89EB8` |
| `"lime"` | `#89F336` |
| `"olive"` | `#3D4127` |
| `"hot_pink"` | `#FF007F` |
| `"magenta"` | `#E1007A` |
| `"electric_purple"` | `#7B2CBF` |
| `"cobalt_blue"` | `#2563EB` |
| `"sun_orange"` | `#FF5E1A` |
| `"acid_yellow"` | `#FFE15D` |
| `"cream"` | `#FAF5EE` |
| `"charcoal"` | `#141418` |

---

## 3. Detalhamento de Cada Bloco

### 3.1 `segments` (`CutSegment[]`) — Timeline Original
Define os trechos mantidos do vídeo bruto (tudo fora desses intervalos é cortado).

| Campo | Tipo | Limites / Valores | Padrão | Descrição |
| --- | --- | --- | --- | --- |
| `start` | `float` | `>= 0.0` | — | Início em segundos no vídeo original. |
| `end` | `float` | `> 0.0` | — | Fim em segundos no vídeo original. |
| `reason` | `string` | — | `""` | Motivo editorial do corte/manutenção. |
| `zoom` | `float` | `1.0` .. `1.25` | `1.0` | Zoom fixo aplicado neste segmento (hard cuts dinâmicos). |
| `camera_motion` | `Literal` | `"none"`, `"snap_zoom"`, `"slow_push_in"` | `"none"` | Movimento de câmera aplicado ao segmento inteiro. |

```json
{
  "start": 1.25,
  "end": 8.4,
  "reason": "Hook inicial limpo sem pausa",
  "zoom": 1.06,
  "camera_motion": "slow_push_in"
}
```

---

### 3.2 `subtitles` (`SubtitleConfig`), `subtitle_replacements` e `subtitle_overrides`

#### `SubtitleConfig`
| Campo | Tipo | Valores / Limites | Padrão | Descrição |
| --- | --- | --- | --- | --- |
| `enabled` | `bool` | `true` / `false` | `true` | Ativa ou desativa legendas. |
| `style` | `Literal` | `"reels_yellow"`, `"reels_white"`, `"above_video_centered"`, `"minimal_bottom"`, `"word_by_word_thin"`, `"none"` | `"reels_yellow"` | Estilo visual das legendas (`above_video_centered` posiciona centralizada logo acima do vídeo no layout 3:4/Card). |
| `font_name` | `string` | Ex: `"Montserrat"`, `"Inter"` | `"Montserrat"` | Nome da fonte (sanitizado contra CSS injection). |
| `accent_color` | `AccentColor` | ver seção 2 | `"pink"` | Cor da palavra ativa destacada. |
| `text_case` | `Literal` | `"default"`, `"uppercase"`, `"lowercase"`, `"sentence"` | `"default"` | Capitalização do texto. |
| `outline` | `bool` | `true` / `false` | `false` | Contorno preto ao redor das letras. |
| `highlight_active_word` | `bool` | `true` / `false` | `true` | Destaque palavra por palavra (estilo Reels/TikTok). |
| `max_words_per_line` | `int` | `1` .. `12` | `4` | Máximo de palavras simultâneas na tela. |
| `font_scale` | `float` | `0.7` .. `1.6` | `1.0` | Multiplicador de tamanho da fonte. |

#### `SubtitleReplacement`
Corrige erros fonéticos/ortográficos do Whisper preservando os timestamps originais da palavra.

```json
{ "wrong": "Isara", "correct": "Iara" }
```

#### `SubtitleStyleOverride` (Timeline Pós-Corte)
Sobrescreve qualquer propriedade de `SubtitleConfig` apenas no intervalo `[start, end]`, voltando automaticamente ao estilo base fora dele.

| Campo | Tipo | Descrição |
| --- | --- | --- |
| `start`, `end` | `float` | Intervalo pós-corte em segundos. |
| `style` | `SubtitleStyle` | Novo estilo ativo nesse trecho. |
| `font_name`, `accent_color`, `text_case`, `outline`, `highlight_active_word`, `max_words_per_line`, `font_scale` | opcionais (`null`) | Sobrescritas pontuais opcionais. |

---

### 3.3 `framing` (`FramingConfig`)
| Campo | Tipo | Valores / Limites | Padrão | Descrição |
| --- | --- | --- | --- | --- |
| `aspect_ratio` | `Literal` | `"original"`, `"16:9"`, `"9:16"` | `"original"` | Proporção do vídeo final. |
| `crop_mode` | `Literal` | `"center"`, `"left"`, `"right"` | `"center"` | Alinhamento horizontal do crop ao converter para 9:16. |
| `zoom` | `float` | `1.0` .. `1.8` | `1.0` | Zoom global sobre o vídeo. |
| `alternate_cut_zoom` | `bool` | `true` / `false` | `false` | Alterna zoom sutil (`1.00` ↔ `1.07`) automaticamente entre cortes secos. |

---

### 3.4 `framed_card` (`FramedCardLayoutConfig`) e `framed_card_overrides`
Coloca o vídeo dentro de um card centralizado ou faixa horizontal sobre um fundo sólido vibrante, com headline acima e tagline abaixo.

| Campo | Tipo | Valores / Limites | Padrão | Descrição |
| --- | --- | --- | --- | --- |
| `enabled` | `bool` | `true` / `false` | `false` | Ativa o layout de card colorido. |
| `background_preset` | `FramedCardBackdropPreset` | ver seção 2 | `"hot_pink"` | Preset de cor chapada do fundo. |
| `background_hex` | `string \| null` | `#RRGGBB` | `null` | Cor hexadecimal customizada (sobrescreve `background_preset`). |
| `card_aspect` | `Literal` | `"portrait_card"`, `"widescreen_16x9"`, `"bottom_3x4"` | `"portrait_card"` | Formato da janela de vídeo no fundo colorido. |
| `card_width_ratio` | `float` | `0.65` .. `1.0` | `0.78` | Largura relativa do card na tela. |
| `card_radius` | `int` | `0` .. `48` | `0` | Arredondamento dos cantos em px (`0` = reto). |
| `top_headline` | `string` | max `120` chars | `""` | Título superior bold acima do vídeo. |
| `bottom_tagline` | `string` | max `120` chars | `""` | Frase fixa opcional abaixo do vídeo. |
| `text_color` | `Literal` | `"white"`, `"black"` | `"white"` | Cor do texto de alto contraste. |
| `font_name` | `string` | Ex: `"Inter"`, `"Montserrat"` | `"Inter"` | Fonte dos textos do card. |

`framed_card_overrides` aceita `start`, `end`, `enabled` e qualquer campo acima opcionalmente para alternar entre tela cheia e card/faixa ao longo do vídeo.

---

### 3.5 `color_grade` e `audio_polish`
- **`color_grade`**:
  - `preset`: `"none"` | `"clean_lofi"` | `"warm_film"` | `"cool_editorial"` | `"vibrant_pop"` | `"moody_contrast"` | `"bw_editorial"`.
  - `film_grain_35mm`: `bool` (textura sutil de grão analógico 35mm).
- **`audio_polish`**:
  - `warm_voice_eq`: `bool` (EQ quente nos graves/médios + highpass 75Hz).
  - `smooth_compressor`: `bool` (compressor + normalização `loudnorm` -16 LUFS).

---

### 3.6 `intro_card` (`IntroCardConfig`)
Tela de abertura animada digitada caractere por caractere com som sincronizado.

| Campo | Valores / Limites | Padrão |
| --- | --- | --- |
| `enabled` | `bool` | `false` |
| `style` | `"terminal_dark"`, `"terminal_light"`, `"rpg_cream"`, `"rpg_night"` | `"terminal_dark"` |
| `text` | `string` (max 90 chars) | `""` |
| `sound_style` | `"keyboard"`, `"rpg_blip"` | `"keyboard"` |
| `duration` | `float` (`1.8` .. `6.0`s) | `3.2` |
| `show_watermark` | `bool` | `false` |
| `watermark_sfx_asset_id` | `string \| null` | `null` (auto-seleciona SFX retrô do catálogo) |

---

### 3.7 Cues Temporizados (Timeline Pós-Corte)

> **Dica de sincronização (`anchor_text`):** em `text_overlays`, `camera_cues`, `retro_windows`, `visual_cues` e `media_grids`, informar `anchor_text` (1 a 4 palavras exatas da fala) faz o sistema travar o `start` ao milissegundo exato em que aquela palavra é dita!

#### `text_overlays` (`TextOverlayCue[]`)
- `text` (1–140 chars), `start`, `end`, `anchor_text?`, `font_name?`, `outline` (`false`), `accent_color` (`"blue"`).
- `kind`: `"chapter_handwritten"` | `"irony_callout"` | `"timeskip_text"` | `"retro_pixel"` | `"impact_word"` | `"hook_headline"`.
- `position`: `"top"` | `"top_left"` | `"top_right"` | `"center"` | `"bottom"`.

#### `motion_cues` (`MotionGraphicCue[]`)
- `kind`:
  - Doodles: `"doodle_arrow_curved"`, `"doodle_circle_highlight"`, `"doodle_underline"`, `"doodle_sparkles"`
  - Stickers pixel art: `"sticker_pixel_heart"`, `"sticker_pixel_coffee"`, `"sticker_pixel_star"`
  - Telas timeskip: `"timeskip_terminal"`, `"timeskip_rpg"` (usam `text?`, ex: `"2 horas depois..."`)
- `start`, `end`, `position` (`"top"`, `"top_left"`, `"top_right"`, `"center"`, `"bottom_left"`, `"bottom_right"`), `accent_color`, `scale` (`0.4`..`2.0`).

#### `camera_cues` (`CameraEffectCue[]`)
- `kind`: `"snap_zoom"` (padrão `1.15`) | `"slow_push_in"` (padrão `1.05`).
- `start`, `end`, `target_scale?` (`1.02`..`1.3`), `anchor_text?`.

#### `retro_windows` (`RetroWindowCue[]`)
- `style`: `"win95"` | `"macos_classic"` | `"retro_cli"`.
- `title` (1–48 chars), `text` (1–160 chars, digitado frame a frame), `start`, `end`, `position`, `icon` (`"info"`, `"warning"`, `"error"`, `"terminal"`, `"none"`), `accent_color`, `scale` (`0.5`..`1.6`), `anchor_text?`.

#### `audio_cues` (`AudioAssetCue[]`)
- `asset_id` (ID exato do `assets/catalog.json`), `kind` (`"sfx"` | `"bgm"`), `start`, `end?`, `volume_db` (`-40.0`..`6.0`; ex: `-6` SFX, `-22` BGM), `fade_in` (`0`..`5`), `fade_out` (`0`..`5`).

#### `visual_cues` (`VisualAssetCue[]`)
- `asset_id`, `kind` (`"overlay"` | `"image"`), `start`, `end`, `scale_ratio` (`0.1`..`1.0`), `opacity` (`0.1`..`1.0`), `chroma_key?` (`"0x00FF00"` / `"0x000000"`), `border_style` (`"none"`, `"white_rounded"`, `"glass"`, `"collage_sticker"`), `animate_pop` (`true`), `anchor_text?`.
- `position`: `"fullscreen"`, `"center"`, `"top"`, `"bottom"`, `"above_video"`, `"below_video"`, `"pip_top_right"`, `"pip_top_left"`, `"pip_bottom_right"`, `"pip_bottom_left"`, `"side_left_upper"`, `"side_right_upper"`, `"side_left_lower"`, `"side_right_lower"`.

#### `media_grids` (`MediaGridCue[]`)
- `asset_ids` (1–9 IDs do catálogo), `columns` (`1`..`3`), `rows` (`1`..`3`), `start`, `end`, `position` (`"center"`, `"top"`, `"bottom"`, `"above_video"`, `"below_video"`), `scale_ratio` (`0.35`..`0.96`), `gap` (`0`..`32` px), `border_style` (`"none"`, `"white_rounded"`, `"dark_rounded"`), `stagger_pop` (`true`), `anchor_text?`.
