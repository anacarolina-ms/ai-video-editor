import React from "react";
import {
  AbsoluteFill,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import {
  FramedCardLayoutProp,
  FramedCardOverrideProp,
  clampFontWeight,
} from "../types";

export interface FramedCardBounds {
  cardWidth: number;
  cardHeight: number;
  cardTop: number;
  cardBottom: number;
}

const FALLBACK_FRAMED_CARD: FramedCardLayoutProp = {
  enabled: false,
  backgroundColor: "#FF007F",
  cardAspect: "portrait_card",
  cardWidthRatio: 0.78,
  cardRadius: 0,
  topHeadline: "",
  bottomTagline: "",
  textColor: "white",
  fontName: "Inter",
};

const PORTRAIT_CARD_HEIGHT_VERTICAL = 0.51;
const PORTRAIT_CARD_HEIGHT_HORIZONTAL = 0.68;
const BOTTOM_3X4_MAX_HEIGHT_RATIO = 0.78;
const DEFAULT_WIDTH_RATIO: Record<NonNullable<FramedCardLayoutProp["cardAspect"]>, number> = {
  portrait_card: 0.78,
  widescreen_16x9: 1.0,
  bottom_3x4: 0.9,
};

export function resolveActiveFramedCard(
  base: FramedCardLayoutProp | undefined,
  overrides: FramedCardOverrideProp[] | undefined,
  timeSec: number
): FramedCardLayoutProp {
  const effectiveBase = base || FALLBACK_FRAMED_CARD;
  if (!overrides || overrides.length === 0) {
    return effectiveBase;
  }
  let matched: FramedCardOverrideProp | undefined;
  for (const ov of overrides) {
    if (timeSec >= ov.startSec && timeSec < ov.endSec) {
      matched = ov;
    }
  }
  if (!matched) {
    return effectiveBase;
  }

  const nextAspect = matched.cardAspect ?? effectiveBase.cardAspect ?? "portrait_card";
  const aspectChanged = Boolean(matched.cardAspect && matched.cardAspect !== effectiveBase.cardAspect);
  const cardWidthRatio =
    matched.cardWidthRatio ?? (aspectChanged ? DEFAULT_WIDTH_RATIO[nextAspect] : effectiveBase.cardWidthRatio);
  const cardRadius =
    matched.cardRadius ?? (aspectChanged && nextAspect === "widescreen_16x9" ? 0 : effectiveBase.cardRadius);

  return {
    enabled: matched.enabled,
    backgroundColor: matched.backgroundColor || effectiveBase.backgroundColor || "#FF007F",
    cardAspect: nextAspect,
    cardWidthRatio,
    cardRadius,
    topHeadline: matched.topHeadline ?? effectiveBase.topHeadline,
    bottomTagline: matched.bottomTagline ?? effectiveBase.bottomTagline,
    textColor: matched.textColor || effectiveBase.textColor,
    fontName: matched.fontName || effectiveBase.fontName,
  };
}

export function computeFramedCardBounds(
  config: FramedCardLayoutProp,
  width: number,
  height: number
): FramedCardBounds {
  const isVertical = height > width;
  const aspect = config.cardAspect ?? "portrait_card";
  const rawWidthRatio =
    aspect === "widescreen_16x9"
      ? 1.0
      : config.cardWidthRatio || DEFAULT_WIDTH_RATIO[aspect];
  const widthRatio = Math.min(1.0, Math.max(0.65, rawWidthRatio));
  const cardWidth = Math.round(width * widthRatio);

  if (aspect === "bottom_3x4") {
    const cardHeight = Math.min(
      Math.round(height * BOTTOM_3X4_MAX_HEIGHT_RATIO),
      Math.round(cardWidth * (4 / 3))
    );
    return { cardWidth, cardHeight, cardTop: Math.max(0, height - cardHeight), cardBottom: height };
  }

  const cardHeight =
    aspect === "widescreen_16x9"
      ? Math.round(cardWidth * (9 / 16))
      : Math.round(height * (isVertical ? PORTRAIT_CARD_HEIGHT_VERTICAL : PORTRAIT_CARD_HEIGHT_HORIZONTAL));
  const cardTop = Math.round((height - cardHeight) / 2);
  return { cardWidth, cardHeight, cardTop, cardBottom: cardTop + cardHeight };
}

interface FramedVideoCardProps {
  config: FramedCardLayoutProp;
  fontWeights?: Record<string, number[]>;
  children: React.ReactNode;
}

/**
 * Centered video card over a high-saturation solid backdrop:
 * - `portrait_card`: centered floating card with breathing room on all 4 sides.
 * - `widescreen_16x9`: preserves full 16:9 widescreen video inside 9:16 with vibrant colored top & bottom borders.
 */
export const FramedVideoCard: React.FC<FramedVideoCardProps> = ({
  config,
  fontWeights,
  children,
}) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const isVertical = height > width;
  const isWidescreen = config.cardAspect === "widescreen_16x9";
  const isBottom3x4 = config.cardAspect === "bottom_3x4";

  const isEnabled = Boolean(config.enabled);
  const { cardWidth, cardHeight, cardTop } = computeFramedCardBounds(
    config,
    width,
    height
  );
  const isFullBleedWidth = !isEnabled || cardWidth >= width - 2;
  const cardRadius = isFullBleedWidth
    ? 0
    : Math.min(48, Math.max(0, config.cardRadius ?? 0));
  const cardBorderRadiusCss = isBottom3x4 && isEnabled
    ? `${cardRadius}px ${cardRadius}px 0 0`
    : `${cardRadius}px`;

  const bgColor = isEnabled ? config.backgroundColor || "#FF007F" : "#000000";
  const fgColor = config.textColor === "black" ? "#111114" : "#FFFFFF";
  const fontFamily = config.fontName
    ? `'${config.fontName}', 'Inter', 'Montserrat', Helvetica, Arial, sans-serif`
    : "'Inter', 'Montserrat', Helvetica, Arial, sans-serif";

  const headlineWeight = clampFontWeight(fontFamily, 800, fontWeights);
  const taglineWeight = clampFontWeight(fontFamily, 700, fontWeights);

  const textEntrance = spring({
    frame,
    fps,
    config: { damping: 16, stiffness: 160, mass: 0.7 },
  });
  const textTranslateY = interpolate(textEntrance, [0, 1], [14, 0]);

  const topHeadlineSize = isVertical ? 58 : 48;
  const bottomTaglineSize = isVertical ? 46 : 38;
  const topMargin = isVertical
    ? Math.round(height * (isWidescreen ? 0.1 : 0.085))
    : Math.round(height * 0.045);
  const bottomMargin = isVertical
    ? Math.round(height * (isWidescreen ? 0.1 : 0.095))
    : Math.round(height * 0.045);

  return (
    <AbsoluteFill
      style={{
        backgroundColor: bgColor,
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        justifyContent: "center",
        fontFamily,
        overflow: "hidden",
      }}
    >
      {/* 1. Top Bold Sans-Serif Hook Headline */}
      {isEnabled && config.topHeadline.trim() !== "" && (
        <div
          style={{
            position: "absolute",
            top: topMargin,
            width: isVertical ? "82%" : "78%",
            textAlign: "center",
            color: fgColor,
            fontFamily,
            fontSize: topHeadlineSize,
            fontWeight: headlineWeight,
            lineHeight: 1.12,
            letterSpacing: "-0.02em",
            opacity: textEntrance,
            transform: `translateY(${textTranslateY.toFixed(2)}px)`,
            textShadow:
              config.textColor === "white"
                ? "0 4px 18px rgba(0, 0, 0, 0.16)"
                : "none",
            pointerEvents: "none",
          }}
        >
          {config.topHeadline}
        </div>
      )}

      {/* 2. Video Container (Full-bleed when disabled; Portrait Card, 16:9 Band or Bottom 3:4 when enabled) */}
      <div
        style={{
          position: "absolute",
          top: isEnabled ? cardTop : 0,
          left: isEnabled ? Math.round((width - cardWidth) / 2) : 0,
          width: isEnabled ? cardWidth : width,
          height: isEnabled ? cardHeight : height,
          borderRadius: cardBorderRadiusCss,
          overflow: "hidden",
          boxShadow: !isEnabled
            ? "none"
            : isFullBleedWidth
              ? "0 14px 36px rgba(0, 0, 0, 0.24)"
              : "0 20px 44px rgba(0, 0, 0, 0.28)",
          backgroundColor: "#000000",
        }}
      >
        {children}
      </div>

      {/* 3. Optional Bottom Impact Tagline */}
      {isEnabled && !isBottom3x4 && config.bottomTagline.trim() !== "" && (
        <div
          style={{
            position: "absolute",
            bottom: bottomMargin,
            width: isVertical ? "78%" : "74%",
            textAlign: "center",
            color: fgColor,
            fontFamily,
            fontSize: bottomTaglineSize,
            fontWeight: taglineWeight,
            lineHeight: 1.18,
            letterSpacing: "-0.015em",
            opacity: textEntrance,
            transform: `translateY(${(-textTranslateY * 0.6).toFixed(2)}px)`,
            textShadow:
              config.textColor === "white"
                ? "0 4px 16px rgba(0, 0, 0, 0.16)"
                : "none",
            pointerEvents: "none",
          }}
        >
          {config.bottomTagline}
        </div>
      )}
    </AbsoluteFill>
  );
};
