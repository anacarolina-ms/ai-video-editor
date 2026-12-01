import React, { useMemo } from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import {
  BRAND_PALETTE,
  FramedCardLayoutProp,
  SubtitleConfigProp,
  SubtitleOverrideProp,
  SubtitleTextCase,
  WordProp,
  clampFontWeight,
} from "../types";
import { computeFramedCardBounds } from "./FramedVideoCard";

interface AnimatedCaptionsProps {
  words: WordProp[];
  config: SubtitleConfigProp;
  overrides?: SubtitleOverrideProp[];
  fontWeights?: Record<string, number[]>;
  framedCard?: FramedCardLayoutProp;
  framedCardActive?: boolean;
  hasBottomTagline?: boolean;
}

interface CaptionPage {
  startMs: number;
  endMs: number;
  words: WordProp[];
  overrideIdx: number;
}

function findOverrideIndex(
  timeSec: number,
  overrides: SubtitleOverrideProp[]
): number {
  let matched = -1;
  for (let i = 0; i < overrides.length; i++) {
    const ov = overrides[i];
    if (timeSec >= ov.startSec && timeSec < ov.endSec) {
      matched = i;
    }
  }
  return matched;
}

function resolveEffectiveConfig(
  base: SubtitleConfigProp,
  override: SubtitleOverrideProp | undefined
): SubtitleConfigProp {
  if (!override) return base;
  return {
    enabled: override.style !== "none",
    style: override.style,
    fontName: override.fontName || base.fontName,
    accentColor: override.accentColor || base.accentColor,
    textCase: override.textCase || base.textCase || "default",
    outline: override.outline ?? base.outline,
    highlightActiveWord: override.highlightActiveWord ?? base.highlightActiveWord,
    maxWordsPerLine: override.maxWordsPerLine ?? base.maxWordsPerLine,
    fontScale: override.fontScale ?? base.fontScale,
  };
}

function applyTextCase(
  text: string,
  textCase: SubtitleTextCase | undefined,
  style: SubtitleConfigProp["style"]
): string {
  const mode = textCase || "default";
  if (mode === "uppercase") return text.toUpperCase();
  if (mode === "lowercase") return text.toLowerCase();
  if (mode === "sentence") return text;
  // default: reels_yellow / reels_white are uppercase; minimal_bottom & word_by_word_thin keep natural case
  return style === "reels_yellow" || style === "reels_white"
    ? text.toUpperCase()
    : text;
}

function buildCaptionPages(
  words: WordProp[],
  baseConfig: SubtitleConfigProp,
  overrides: SubtitleOverrideProp[],
  maxCharsPerPage: number
): CaptionPage[] {
  if (!words.length) return [];

  const pages: CaptionPage[] = [];
  let current: WordProp[] = [];
  let currentOverrideIdx = -1;
  let charCount = 0;

  for (const w of words) {
    const token = w.text.trim();
    if (!token) continue;

    const ovIdx = findOverrideIndex(w.startMs / 1000, overrides);
    const effCfg = resolveEffectiveConfig(
      baseConfig,
      ovIdx >= 0 ? overrides[ovIdx] : undefined
    );
    const maxWords = Math.max(1, effCfg.maxWordsPerLine);

    const prev = current[current.length - 1];
    const gapMs = prev ? w.startMs - prev.endMs : 0;
    const styleChanged = current.length > 0 && ovIdx !== currentOverrideIdx;
    const wouldExceedWords = current.length >= maxWords;
    const wouldExceedChars =
      current.length > 0 && charCount + token.length + 1 > maxCharsPerPage;
    const endsSentence = prev ? /[.!?…]$/.test(prev.text.trim()) : false;

    if (
      current.length > 0 &&
      (styleChanged || wouldExceedWords || wouldExceedChars || gapMs > 650 || endsSentence)
    ) {
      pages.push({
        startMs: current[0].startMs,
        endMs: current[current.length - 1].endMs,
        words: current,
        overrideIdx: currentOverrideIdx,
      });
      current = [];
      charCount = 0;
    }

    if (current.length === 0) {
      currentOverrideIdx = ovIdx;
    }
    current.push(w);
    charCount += token.length + 1;
  }

  if (current.length > 0) {
    pages.push({
      startMs: current[0].startMs,
      endMs: current[current.length - 1].endMs,
      words: current,
      overrideIdx: currentOverrideIdx,
    });
  }

  return pages;
}

export const AnimatedCaptions: React.FC<AnimatedCaptionsProps> = ({
  words,
  config,
  overrides = [],
  fontWeights,
  framedCard,
  framedCardActive = false,
  hasBottomTagline = false,
}) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();

  const isVertical = height > width;
  const maxCharsPerPage = isVertical ? 26 : 52;

  const pages = useMemo(
    () => buildCaptionPages(words, config, overrides, maxCharsPerPage),
    [words, config, overrides, maxCharsPerPage]
  );

  if (words.length === 0) {
    return null;
  }

  const currentTimeSec = frame / fps;
  const currentTimeMs = currentTimeSec * 1000;
  const activeOverrideIdx = findOverrideIndex(currentTimeSec, overrides);
  const activeOverride =
    activeOverrideIdx >= 0 ? overrides[activeOverrideIdx] : undefined;
  const effective = resolveEffectiveConfig(config, activeOverride);

  if (!effective.enabled || effective.style === "none") {
    return null;
  }

  const fontFamily = effective.fontName
    ? `'${effective.fontName}', 'Inter', 'Montserrat', sans-serif`
    : "'Inter', 'Montserrat', sans-serif";

  // Dedicated mode: word-by-word thin caption positioned at 2/3 of the screen height
  if (effective.style === "word_by_word_thin") {
    let activeWord: WordProp | undefined;
    for (const w of words) {
      if (currentTimeMs >= w.startMs && currentTimeMs <= w.endMs + 80) {
        activeWord = w;
      }
    }
    if (!activeWord) {
      return null;
    }

    const wordStartFrame = Math.round((activeWord.startMs / 1000) * fps);
    const enter = spring({
      frame: Math.max(0, frame - wordStartFrame),
      fps,
      config: { damping: 18, stiffness: 240, mass: 0.55 },
    });
    const scale = interpolate(enter, [0, 1], [0.94, 1]);
    const fontSize = Math.round(
      (isVertical ? 52 : 46) * (effective.fontScale || 1.0)
    );
    const thinWeight = clampFontWeight(fontFamily, 300, fontWeights);
    const displayText = applyTextCase(
      activeWord.text,
      effective.textCase,
      effective.style
    );
    const explicitAccent =
      activeOverride?.accentColor
        ? BRAND_PALETTE[activeOverride.accentColor]
        : "#FFFFFF";

    const wordY = framedCard?.enabled
      ? (() => {
          const { cardTop, cardHeight } = computeFramedCardBounds(
            framedCard,
            width,
            height
          );
          return Math.round(cardTop + cardHeight * 0.72);
        })()
      : Math.round(height * 0.6);

    return (
      <div
        style={{
          position: "absolute",
          left: 0,
          right: 0,
          top: wordY,
          transform: "translateY(-50%)",
          display: "flex",
          justifyContent: "center",
          paddingLeft: isVertical ? 64 : 140,
          paddingRight: isVertical ? 64 : 140,
          pointerEvents: "none",
        }}
      >
        <span
          style={{
            display: "inline-block",
            fontFamily,
            fontSize,
            fontWeight: thinWeight,
            color: explicitAccent || "#FFFFFF",
            letterSpacing: "0.02em",
            lineHeight: 1.15,
            textAlign: "center",
            opacity: Math.min(1, enter * 1.25),
            transform: `scale(${scale.toFixed(4)})`,
            textShadow: effective.outline
              ? "0 2px 0 #000, 0 -2px 0 #000, 2px 0 0 #000, -2px 0 0 #000"
              : "0 2px 12px rgba(0, 0, 0, 0.36)",
          }}
        >
          {displayText}
        </span>
      </div>
    );
  }

  if (pages.length === 0) {
    return null;
  }

  const activePage = pages.find(
    (p) => currentTimeMs >= p.startMs && currentTimeMs <= p.endMs + 120
  );

  if (!activePage) {
    return null;
  }

  const accentHex = BRAND_PALETTE[effective.accentColor] || BRAND_PALETTE.pink;
  const isMinimal = effective.style === "minimal_bottom";
  const isReelsWhite = effective.style === "reels_white";
  const isAboveVideo = effective.style === "above_video_centered";

  const baseFontSize = isVertical
    ? isMinimal
      ? 42
      : isAboveVideo
        ? 56
        : 64
    : isMinimal
      ? 46
      : 58;
  const fontSize = Math.round(baseFontSize * (effective.fontScale || 1.0));

  // Para `above_video_centered`, ancora a legenda logo acima da borda superior do card/vídeo 3:4
  // (crescendo para cima em múltiplas linhas, sempre próxima do vídeo e centralizada).
  const aboveVideoBottomOffset =
    isAboveVideo && framedCard?.enabled
      ? (() => {
          const { cardTop } = computeFramedCardBounds(framedCard, width, height);
          const gapPx = Math.round(height * 0.024);
          return Math.max(gapPx, height - cardTop + gapPx);
        })()
      : null;

  const bottomOffset = framedCardActive
    ? isVertical
      ? hasBottomTagline
        ? Math.round(height * 0.21)
        : Math.round(height * 0.1)
      : hasBottomTagline
        ? Math.round(height * 0.14)
        : Math.round(height * 0.045)
    : isVertical
      ? Math.round(height * 0.19)
      : Math.round(height * 0.085);

  const useDarkTextOnLightCard =
    isAboveVideo && Boolean(framedCard?.enabled) && framedCard?.textColor === "black";
  const baseTextColor = useDarkTextOnLightCard ? "#111114" : "#FFFFFF";

  const textShadow = effective.outline
    ? "0 3px 0 #000, 0 -3px 0 #000, 3px 0 0 #000, -3px 0 0 #000, 2px 2px 0 #000, -2px -2px 0 #000, 2px -2px 0 #000, -2px 2px 0 #000"
    : useDarkTextOnLightCard
      ? "none"
      : isMinimal
        ? "0 4px 12px rgba(0, 0, 0, 0.42)"
        : "0 4px 16px rgba(0, 0, 0, 0.35)";

  return (
    <div
      style={{
        position: "absolute",
        left: 0,
        right: 0,
        ...(aboveVideoBottomOffset !== null
          ? { bottom: aboveVideoBottomOffset }
          : isAboveVideo
            ? { top: Math.round(height * 0.16) }
            : { bottom: bottomOffset }),
        display: "flex",
        justifyContent: "center",
        paddingLeft: isVertical ? 64 : 140,
        paddingRight: isVertical ? 64 : 140,
        pointerEvents: "none",
      }}
    >
      <div
        style={{
          display: "flex",
          flexWrap: "wrap",
          justifyContent: "center",
          alignItems: "baseline",
          gap: `6px ${Math.round(fontSize * 0.28)}px`,
          maxWidth: "100%",
          textAlign: "center",
          fontFamily,
          fontSize,
          fontWeight: clampFontWeight(
            fontFamily,
            isMinimal ? 600 : 800,
            fontWeights
          ),
          lineHeight: 1.22,
          letterSpacing: isMinimal ? "0.01em" : "0.02em",
        }}
      >
        {activePage.words.map((word, idx) => {
          const isActive =
            !isReelsWhite &&
            effective.highlightActiveWord &&
            currentTimeMs >= word.startMs &&
            currentTimeMs <= word.endMs + 60;

          const wordStartFrame = Math.round((word.startMs / 1000) * fps);
          const pop = isActive
            ? spring({
                frame: Math.max(0, frame - wordStartFrame),
                fps,
                config: { damping: 14, stiffness: 260, mass: 0.5 },
              })
            : 0;

          const scale = isActive ? 1 + pop * 0.08 : 1;
          const displayText = applyTextCase(
            word.text,
            effective.textCase,
            effective.style
          );

          return (
            <span
              key={`${word.startMs}-${idx}`}
              style={{
                display: "inline-block",
                color: isReelsWhite
                  ? baseTextColor
                  : isActive
                    ? accentHex
                    : baseTextColor,
                textShadow,
                transform: isReelsWhite ? "none" : `scale(${scale})`,
                transformOrigin: "center bottom",
                whiteSpace: "pre-wrap",
              }}
            >
              {displayText}
            </span>
          );
        })}
      </div>
    </div>
  );
};
