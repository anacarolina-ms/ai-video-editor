export type AccentColorName =
  | "blue"
  | "pink"
  | "soft_pink"
  | "lime"
  | "olive"
  | "orange"
  | "purple"
  | "white"
  | "yellow";

export const BRAND_PALETTE: Record<AccentColorName, string> = {
  blue: "#4CC9F0",
  pink: "#FF6EC7",
  soft_pink: "#E89EB8",
  lime: "#89F336",
  olive: "#3D4127",
  orange: "#FF9F43",
  purple: "#B388FF",
  white: "#FFFFFF",
  yellow: "#FFE15D",
};

export type ColorGradePreset =
  | "none"
  | "clean_lofi"
  | "warm_film"
  | "cool_editorial"
  | "vibrant_pop"
  | "moody_contrast"
  | "bw_editorial";

export type CameraMotionType = "none" | "snap_zoom" | "slow_push_in";

export interface TimelineSegmentProp {
  /** Start time in the ORIGINAL source video (seconds). */
  sourceStart: number;
  /** End time in the ORIGINAL source video (seconds). */
  sourceEnd: number;
  /** Start time in the EDITED timeline (seconds). */
  timelineStart: number;
  /** Duration of this segment (seconds). */
  duration: number;
  /** Per-segment zoom factor (e.g. 1.0 to 1.15). */
  zoom: number;
  /** Dynamic camera motion applied to this segment. */
  cameraMotion?: CameraMotionType;
  /** Starting scale for animated segment zoom. */
  zoomFrom?: number;
  /** Ending/target scale for animated segment zoom. */
  zoomTo?: number;
}

export interface WordProp {
  text: string;
  /** Milliseconds from the start of the EDITED timeline. */
  startMs: number;
  /** Milliseconds from the start of the EDITED timeline. */
  endMs: number;
}

export type SubtitleStyleName =
  | "reels_yellow"
  | "reels_white"
  | "minimal_bottom"
  | "word_by_word_thin"
  | "above_video_centered"
  | "none";

export type SubtitleTextCase = "default" | "uppercase" | "lowercase" | "sentence";

export interface SubtitleConfigProp {
  enabled: boolean;
  style: SubtitleStyleName;
  fontName: string;
  accentColor: AccentColorName;
  textCase?: SubtitleTextCase;
  outline: boolean;
  highlightActiveWord: boolean;
  maxWordsPerLine: number;
  fontScale: number;
}

export interface SubtitleOverrideProp {
  startSec: number;
  endSec: number;
  style: SubtitleStyleName;
  fontName?: string | null;
  accentColor?: AccentColorName | null;
  textCase?: SubtitleTextCase | null;
  outline?: boolean | null;
  highlightActiveWord?: boolean | null;
  maxWordsPerLine?: number | null;
  fontScale?: number | null;
}

export interface IntroCardProp {
  enabled: boolean;
  style: "terminal_dark" | "terminal_light" | "rpg_cream" | "rpg_night";
  text: string;
  durationSec: number;
  typingAudioUrl?: string;
  isRealKeyboardAudio?: boolean;
  brandHandle: string;
}

export interface TextOverlayProp {
  text: string;
  kind:
    | "chapter_handwritten"
    | "irony_callout"
    | "timeskip_text"
    | "retro_pixel"
    | "impact_word"
    | "hook_headline";
  fontName?: string | null;
  outline: boolean;
  startSec: number;
  endSec: number;
  position: "top" | "top_left" | "top_right" | "center" | "bottom";
  accentColor: AccentColorName;
}

export type VisualCueMode =
  | "fullscreen"
  | "pip_top_right"
  | "pip_top_left"
  | "pip_bottom_right"
  | "pip_bottom_left"
  | "side_left_upper"
  | "side_right_upper"
  | "side_left_lower"
  | "side_right_lower"
  | "above_video"
  | "below_video"
  | "top_overlay"
  | "bottom_overlay"
  | "center_overlay";

export interface VisualCueProp {
  url: string;
  kind: "video" | "image";
  startSec: number;
  endSec: number;
  mode: VisualCueMode;
  scale: number;
  x?: number | null;
  y?: number | null;
  opacity?: number;
  borderStyle?: "none" | "white_rounded" | "glass" | "collage_sticker";
  animatePop?: boolean;
}

export interface MediaGridItemProp {
  url: string;
  kind: "video" | "image";
}

export interface MediaGridProp {
  items: MediaGridItemProp[];
  columns: number;
  rows: number;
  startSec: number;
  endSec: number;
  position: "center" | "top" | "bottom" | "above_video" | "below_video";
  scaleRatio: number;
  gap: number;
  borderStyle: "white_rounded" | "dark_rounded" | "none";
  staggerPop: boolean;
}

export type FramedCardAspect = "portrait_card" | "widescreen_16x9" | "bottom_3x4";

export interface FramedCardLayoutProp {
  enabled: boolean;
  backgroundColor: string;
  cardAspect?: FramedCardAspect;
  cardWidthRatio: number;
  cardRadius: number;
  topHeadline: string;
  bottomTagline: string;
  textColor: "white" | "black";
  fontName: string;
}

export interface FramedCardOverrideProp {
  startSec: number;
  endSec: number;
  enabled: boolean;
  backgroundColor?: string | null;
  cardAspect?: FramedCardAspect | null;
  cardWidthRatio?: number | null;
  cardRadius?: number | null;
  topHeadline?: string | null;
  bottomTagline?: string | null;
  textColor?: "white" | "black" | null;
  fontName?: string | null;
}

export interface CameraCueProp {
  kind: "snap_zoom" | "slow_push_in";
  startSec: number;
  endSec: number;
  targetScale: number;
}

export type RetroWindowStyle = "win95" | "macos_classic" | "retro_cli";
export type RetroWindowIcon = "info" | "warning" | "error" | "terminal" | "none";

export interface RetroWindowProp {
  style: RetroWindowStyle;
  title: string;
  text: string;
  startSec: number;
  endSec: number;
  position: "top" | "top_left" | "top_right" | "center" | "bottom_left" | "bottom_right";
  icon: RetroWindowIcon;
  accentColor: AccentColorName;
  scale: number;
}

export type MotionAssetKind =
  | "doodle_arrow_curved"
  | "doodle_circle_highlight"
  | "doodle_underline"
  | "doodle_sparkles"
  | "sticker_pixel_heart"
  | "sticker_pixel_coffee"
  | "sticker_pixel_star"
  | "timeskip_terminal"
  | "timeskip_rpg";

export interface MotionCueProp {
  kind: MotionAssetKind;
  startSec: number;
  endSec: number;
  position: "top" | "top_left" | "top_right" | "center" | "bottom_left" | "bottom_right";
  accentColor: AccentColorName;
  scale: number;
  text?: string | null;
}

export interface AudioCueProp {
  url: string;
  startSec: number;
  durationSec?: number;
  volume: number;
}

export interface FontFaceProp {
  family: string;
  url: string;
  weight?: string;
  style?: string;
}

export type MainVideoProps = {
  /** Logical composition width (1920 for 16:9, 1080 for 9:16). Scaled via --scale. */
  width: number;
  /** Logical composition height (1080 for 16:9, 1920 for 9:16). Scaled via --scale. */
  height: number;
  fps: number;
  durationInFrames: number;

  /** HTTP URL of the source video on the ephemeral local Range server. */
  sourceVideoUrl: string;
  /** Optional pre-processed (EQ/compressor/loudnorm) voice audio URL. */
  polishedAudioUrl?: string;
  /** Crop alignment when framing differs from source aspect ratio. */
  cropMode: "center" | "left" | "right";
  globalZoom: number;

  /** Color grade & analog grain settings. */
  colorPreset: ColorGradePreset;
  filmGrain35mm: boolean;

  /** Ordered timeline segments from the source video. */
  segments: TimelineSegmentProp[];

  /** Remapped and proofread word-level timestamps. */
  words: WordProp[];
  subtitles: SubtitleConfigProp;
  /** Optional timed subtitle style overrides (e.g. style Y from 30s to 60s, then back to base style X). */
  subtitleOverrides?: SubtitleOverrideProp[];

  /** Animated glassmorphism Terminal or 16-bit RPG intro card. */
  introCard: IntroCardProp;

  /** Short watermark shown after intro in VT323. */
  watermarkText: string;
  /** Optional SFX synced with watermark entrance. */
  watermarkAudioUrl?: string;

  /** Kinetic impact words & stylized text overlays. */
  textOverlays: TextOverlayProp[];

  /** B-roll, memes, GIFs, overlays. */
  visualCues: VisualCueProp[];

  /** Centered media grids (3x1, 1x3, 2x2, 3x3, etc.) with crisp borders between tiles. */
  mediaGrids?: MediaGridProp[];

  /** Procedural animated React/SVG doodles, pixel stickers, and timeskip cards. */
  motionCues: MotionCueProp[];

  /** Timeline-level dynamic camera effects (Snap Zoom & Slow Push-in). */
  cameraCues?: CameraCueProp[];

  /** Floating retro OS / CLI dialog windows with frame-by-frame typing. */
  retroWindows?: RetroWindowProp[];
  /** Optional real keyboard typing WAV (`quick-imac-keyboard.wav`) trimmed to typing frames. */
  keyboardTypingAudioUrl?: string;

  /** Optional centered floating video card over a vibrant solid backdrop with top/bottom bold typography. */
  framedCard?: FramedCardLayoutProp;
  /** Optional timed overrides for the framed card layout (e.g. portrait_card 0-30s, widescreen_16x9 31-60s). */
  framedCardOverrides?: FramedCardOverrideProp[];

  /** Background music & sound effects. */
  bgm?: {
    url: string;
    volume: number;
  };
  sfxCues: AudioCueProp[];

  /** Custom fonts served from the local brand kit. */
  fonts: FontFaceProp[];
  /** Real available OS/2 weights per font family (e.g. { VT323: [400], Montserrat: [400, 700] }). */
  fontWeights: Record<string, number[]>;
};

export function clampFontWeight(
  fontFamilyCss: string,
  desiredWeight: number,
  fontWeights: Record<string, number[]> | undefined
): number {
  if (!fontWeights) return desiredWeight;
  const primary = fontFamilyCss.split(",")[0]?.replace(/['"]/g, "").trim();
  if (!primary) return desiredWeight;
  const available = fontWeights[primary];
  if (!available || available.length === 0) return desiredWeight;
  let best = available[0];
  let bestDiff = Math.abs(desiredWeight - best);
  for (const w of available) {
    const diff = Math.abs(desiredWeight - w);
    if (diff < bestDiff || (diff === bestDiff && w > best)) {
      best = w;
      bestDiff = diff;
    }
  }
  return best;
}

export const DEFAULT_MAIN_VIDEO_PROPS: MainVideoProps = {
  width: 1920,
  height: 1080,
  fps: 30,
  durationInFrames: 90,
  sourceVideoUrl: "",
  cropMode: "center",
  globalZoom: 1.0,
  colorPreset: "clean_lofi",
  filmGrain35mm: false,
  segments: [],
  words: [],
  subtitles: {
    enabled: true,
    style: "minimal_bottom",
    fontName: "Montserrat",
    accentColor: "pink",
    textCase: "default",
    outline: false,
    highlightActiveWord: true,
    maxWordsPerLine: 6,
    fontScale: 1.0,
  },
  subtitleOverrides: [],
  introCard: {
    enabled: false,
    style: "terminal_dark",
    text: "ai video editor v1",
    durationSec: 3.0,
    brandHandle: "creator@dev",
  },
  watermarkText: "",
  textOverlays: [],
  visualCues: [],
  mediaGrids: [],
  motionCues: [],
  cameraCues: [],
  retroWindows: [],
  framedCard: {
    enabled: false,
    backgroundColor: "#FF007F",
    cardAspect: "portrait_card",
    cardWidthRatio: 0.78,
    cardRadius: 0,
    topHeadline: "",
    bottomTagline: "",
    textColor: "white",
    fontName: "Inter",
  },
  framedCardOverrides: [],
  sfxCues: [],
  fonts: [],
  fontWeights: {},
};
