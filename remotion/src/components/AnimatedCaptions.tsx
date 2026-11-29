import React, { useMemo } from "react";
import { spring, useCurrentFrame, useVideoConfig } from "remotion";
import {
  BRAND_PALETTE,
  SubtitleConfigProp,
  WordProp,
  clampFontWeight,
} from "../types";

interface AnimatedCaptionsProps {
  words: WordProp[];
  config: SubtitleConfigProp;
  fontWeights?: Record<string, number[]>;
}

interface CaptionPage {
  startMs: number;
  endMs: number;
  words: WordProp[];
}

function buildCaptionPages(
  words: WordProp[],
  maxWordsPerLine: number,
  maxCharsPerPage: number
): CaptionPage[] {
  if (!words.length) return [];

  const pages: CaptionPage[] = [];
  let current: WordProp[] = [];
  let charCount = 0;

  for (const w of words) {
    const token = w.text.trim();
    if (!token) continue;

    const prev = current[current.length - 1];
    const gapMs = prev ? w.startMs - prev.endMs : 0;
    const wouldExceedWords = current.length >= maxWordsPerLine;
    const wouldExceedChars =
      current.length > 0 && charCount + token.length + 1 > maxCharsPerPage;
    const endsSentence = prev ? /[.!?…]$/.test(prev.text.trim()) : false;

    if (
      current.length > 0 &&
      (wouldExceedWords || wouldExceedChars || gapMs > 650 || endsSentence)
    ) {
      pages.push({
        startMs: current[0].startMs,
        endMs: current[current.length - 1].endMs,
        words: current,
      });
      current = [];
      charCount = 0;
    }

    current.push(w);
    charCount += token.length + 1;
  }

  if (current.length > 0) {
    pages.push({
      startMs: current[0].startMs,
      endMs: current[current.length - 1].endMs,
      words: current,
    });
  }

  return pages;
}

export const AnimatedCaptions: React.FC<AnimatedCaptionsProps> = ({
  words,
  config,
  fontWeights,
}) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();

  const isVertical = height > width;
  const maxCharsPerPage = isVertical ? 26 : 52;

  const pages = useMemo(
    () =>
      buildCaptionPages(
        words,
        Math.max(1, config.maxWordsPerLine),
        maxCharsPerPage
      ),
    [words, config.maxWordsPerLine, maxCharsPerPage]
  );

  if (!config.enabled || config.style === "none" || pages.length === 0) {
    return null;
  }

  const currentTimeMs = (frame / fps) * 1000;
  const activePage = pages.find(
    (p) => currentTimeMs >= p.startMs && currentTimeMs <= p.endMs + 120
  );

  if (!activePage) {
    return null;
  }

  const accentHex = BRAND_PALETTE[config.accentColor] || BRAND_PALETTE.pink;
  const isMinimal = config.style === "minimal_bottom";
  const isUppercase = !isMinimal;

  const baseFontSize = isVertical
    ? isMinimal
      ? 42
      : 64
    : isMinimal
      ? 46
      : 58;
  const fontSize = Math.round(baseFontSize * (config.fontScale || 1.0));

  const bottomOffset = isVertical
    ? Math.round(height * 0.19)
    : Math.round(height * 0.085);

  const fontFamily = config.fontName
    ? `'${config.fontName}', 'Montserrat', 'Inter', sans-serif`
    : "'Montserrat', 'Inter', sans-serif";

  const textShadow = config.outline
    ? "0 3px 0 #000, 0 -3px 0 #000, 3px 0 0 #000, -3px 0 0 #000, 2px 2px 0 #000, -2px -2px 0 #000, 2px -2px 0 #000, -2px 2px 0 #000"
    : isMinimal
      ? "0 4px 12px rgba(0, 0, 0, 0.42)"
      : "0 4px 16px rgba(0, 0, 0, 0.35)";

  return (
    <div
      style={{
        position: "absolute",
        left: 0,
        right: 0,
        bottom: bottomOffset,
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
          fontWeight: clampFontWeight(fontFamily, isMinimal ? 600 : 800, fontWeights),
          lineHeight: 1.22,
          letterSpacing: isMinimal ? "0.01em" : "0.02em",
        }}
      >
        {activePage.words.map((word, idx) => {
          const isActive =
            config.highlightActiveWord &&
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
          const displayText = isUppercase
            ? word.text.toUpperCase()
            : word.text;

          return (
            <span
              key={`${word.startMs}-${idx}`}
              style={{
                display: "inline-block",
                color: isActive ? accentHex : "#FFFFFF",
                textShadow,
                transform: `scale(${scale})`,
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
