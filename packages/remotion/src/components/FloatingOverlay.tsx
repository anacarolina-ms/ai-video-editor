import React from "react";
import {
  Img,
  OffthreadVideo,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { FramedCardLayoutProp, VisualCueProp } from "../types";
import { computeFramedCardBounds } from "./FramedVideoCard";

interface FloatingOverlayProps {
  cue: VisualCueProp;
  durationFrames: number;
  framedCard?: FramedCardLayoutProp;
  reserveCaptionAboveVideo?: boolean;
}

interface OverlayLayout {
  maxBoxW: number;
  maxBoxH: number;
  anchorStyle: React.CSSProperties;
}

function resolveOverlayLayout(
  cue: VisualCueProp,
  width: number,
  height: number,
  framedCard?: FramedCardLayoutProp,
  reserveCaptionAboveVideo = false
): OverlayLayout {
  const isVertical = height > width;
  const marginX = isVertical ? 32 : 48;
  const marginTop = isVertical ? 96 : 48;
  const marginBottom = isVertical ? 260 : 100;
  const sideMarginX = isVertical ? 28 : 48;
  const cardGap = isVertical ? 32 : 20;

  const baseAnchor: React.CSSProperties = {
    position: "absolute",
    display: "flex",
    pointerEvents: "none",
  };

  if (typeof cue.x === "number" && typeof cue.y === "number") {
    const maxBoxW = Math.round(width * Math.min(0.95, Math.max(0.12, cue.scale || 0.45)));
    const maxBoxH = Math.round(height * Math.min(0.85, Math.max(0.15, (cue.scale || 0.45) * 1.15)));
    return {
      maxBoxW,
      maxBoxH,
      anchorStyle: {
        ...baseAnchor,
        left: Math.round(width * cue.x),
        top: Math.round(height * cue.y),
        transform: "translate(-50%, -50%)",
        alignItems: "center",
        justifyContent: "center",
      },
    };
  }

  if (cue.mode.startsWith("pip_")) {
    const maxBoxW = Math.round(width * Math.min(0.45, Math.max(0.22, cue.scale || 0.38)));
    const maxBoxH = Math.round(maxBoxW * 0.95);
    const isTop = cue.mode === "pip_top_left" || cue.mode === "pip_top_right";
    const isLeft = cue.mode === "pip_top_left" || cue.mode === "pip_bottom_left";
    return {
      maxBoxW,
      maxBoxH,
      anchorStyle: {
        ...baseAnchor,
        ...(isTop ? { top: marginTop } : { bottom: marginBottom }),
        ...(isLeft ? { left: marginX } : { right: marginX }),
        alignItems: isTop ? "flex-start" : "flex-end",
        justifyContent: isLeft ? "flex-start" : "flex-end",
      },
    };
  }

  if (cue.mode.startsWith("side_")) {
    const maxBoxW = Math.round(width * Math.min(0.44, Math.max(0.2, cue.scale || 0.34)));
    const isUpper = cue.mode === "side_left_upper" || cue.mode === "side_right_upper";
    const isLeft = cue.mode === "side_left_upper" || cue.mode === "side_left_lower";
    return {
      maxBoxW,
      maxBoxH: maxBoxW,
      anchorStyle: {
        ...baseAnchor,
        ...(isUpper
          ? { top: Math.round(height * (isVertical ? 0.19 : 0.12)) }
          : { bottom: Math.round(height * (isVertical ? 0.17 : 0.12)) }),
        ...(isLeft ? { left: sideMarginX } : { right: sideMarginX }),
        alignItems: isUpper ? "flex-start" : "flex-end",
        justifyContent: isLeft ? "flex-start" : "flex-end",
      },
    };
  }

  if (cue.mode === "above_video" || cue.mode === "below_video") {
    const isAbove = cue.mode === "above_video";
    const maxBoxW = Math.round(width * Math.min(0.76, Math.max(0.3, cue.scale || 0.56)));
    if (framedCard?.enabled) {
      const { cardTop, cardBottom } = computeFramedCardBounds(framedCard, width, height);
      const aboveOffset =
        isAbove && reserveCaptionAboveVideo
          ? Math.round(height * (isVertical ? 0.115 : 0.14))
          : cardGap;
      const maxBoxH = isAbove
        ? Math.max(120, cardTop - aboveOffset - 32)
        : Math.max(160, height - cardBottom - cardGap - 44);
      return {
        maxBoxW,
        maxBoxH,
        anchorStyle: {
          ...baseAnchor,
          left: 0,
          right: 0,
          ...(isAbove ? { bottom: height - cardTop + aboveOffset } : { top: cardBottom + cardGap }),
          alignItems: isAbove ? "flex-end" : "flex-start",
          justifyContent: "center",
        },
      };
    }
    return {
      maxBoxW,
      maxBoxH: Math.round(height * 0.28),
      anchorStyle: {
        ...baseAnchor,
        left: 0,
        right: 0,
        ...(isAbove ? { top: marginTop } : { bottom: marginBottom }),
        justifyContent: "center",
      },
    };
  }

  if (cue.mode === "top_overlay" || cue.mode === "bottom_overlay") {
    const isTop = cue.mode === "top_overlay";
    const maxBoxW = Math.round(width * Math.min(0.68, Math.max(0.24, cue.scale || 0.38)));
    return {
      maxBoxW,
      maxBoxH: Math.round(maxBoxW * 0.72),
      anchorStyle: {
        ...baseAnchor,
        left: 0,
        right: 0,
        ...(isTop ? { top: marginTop } : { bottom: marginBottom }),
        justifyContent: "center",
      },
    };
  }

  const maxBoxW = Math.round(width * Math.min(0.66, Math.max(0.22, cue.scale || 0.38)));
  return {
    maxBoxW,
    maxBoxH: Math.round(height * 0.38),
    anchorStyle: {
      ...baseAnchor,
      left: 0,
      right: 0,
      top: Math.round(height * (isVertical ? 0.2 : 0.16)),
      justifyContent: "center",
    },
  };
}

export const FloatingOverlay: React.FC<FloatingOverlayProps> = ({
  cue,
  durationFrames,
  framedCard,
  reserveCaptionAboveVideo = false,
}) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();

  const isFullscreen = cue.mode === "fullscreen";
  const animatePop = cue.animatePop !== false && !isFullscreen;
  const borderStyle = isFullscreen ? "none" : cue.borderStyle || "none";
  const isCollageSticker = borderStyle === "collage_sticker";
  const baseOpacity = cue.opacity ?? 1.0;

  const popIn = animatePop
    ? spring({
        frame,
        fps,
        config: isCollageSticker
          ? { damping: 12, mass: 0.5, stiffness: 100 }
          : { damping: 14, stiffness: 185, mass: 0.72 },
      })
    : 1;

  const exitFrames = Math.min(6, Math.max(2, Math.floor(durationFrames * 0.2)));
  const exitProgress = interpolate(
    frame,
    [Math.max(0, durationFrames - exitFrames), durationFrames],
    [1, 0],
    { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
  );

  const scaleAnim = animatePop ? popIn * (0.88 + 0.12 * exitProgress) : 1;
  const opacityAnim =
    baseOpacity * (animatePop ? Math.min(1, popIn * 1.4) : 1) * exitProgress;
  const floatY = !isFullscreen ? Math.sin(frame / 16) * 3 : 0;

  if (isFullscreen) {
    const fullStyle: React.CSSProperties = {
      width: "100%",
      height: "100%",
      objectFit: "cover",
      display: "block",
    };
    return (
      <div style={{ position: "absolute", inset: 0, pointerEvents: "none", opacity: opacityAnim }}>
        {cue.kind === "video" ? (
          <OffthreadVideo src={cue.url} muted style={fullStyle} onError={() => undefined} />
        ) : (
          <Img src={cue.url} style={fullStyle} onError={() => undefined} />
        )}
      </div>
    );
  }

  const { maxBoxW, maxBoxH, anchorStyle } = resolveOverlayLayout(
    cue,
    width,
    height,
    framedCard,
    reserveCaptionAboveVideo
  );

  let frameStyle: React.CSSProperties = {
    display: "inline-flex",
    width: "fit-content",
    height: "fit-content",
    maxWidth: maxBoxW,
    maxHeight: maxBoxH,
    opacity: opacityAnim,
    transform: `translateY(${floatY.toFixed(2)}px) scale(${scaleAnim.toFixed(4)})`,
    transformOrigin: "center center",
  };

  const mediaStyle: React.CSSProperties = {
    display: "block",
    width: "auto",
    height: "auto",
    maxWidth: maxBoxW,
    maxHeight: maxBoxH,
    objectFit: "contain",
  };

  if (borderStyle === "white_rounded") {
    frameStyle = {
      ...frameStyle,
      overflow: "hidden",
      borderRadius: 14,
      border: "2px solid rgba(255, 255, 255, 0.96)",
      boxShadow: "0 14px 36px rgba(0, 0, 0, 0.42)",
    };
  } else if (borderStyle === "glass") {
    frameStyle = {
      ...frameStyle,
      overflow: "hidden",
      borderRadius: 16,
      border: "2px solid rgba(255, 255, 255, 0.38)",
      boxShadow: "0 14px 36px rgba(0, 0, 0, 0.38)",
      backdropFilter: "blur(10px)",
      WebkitBackdropFilter: "blur(10px)",
    };
  } else {
    frameStyle = {
      ...frameStyle,
      filter: isCollageSticker
        ? "drop-shadow(0 10px 20px rgba(0, 0, 0, 0.28))"
        : "drop-shadow(0 8px 18px rgba(0, 0, 0, 0.24))",
    };
  }

  return (
    <div style={anchorStyle}>
      <div style={frameStyle}>
        {cue.kind === "video" ? (
          <OffthreadVideo src={cue.url} muted style={mediaStyle} onError={() => undefined} />
        ) : (
          <Img src={cue.url} style={mediaStyle} onError={() => undefined} />
        )}
      </div>
    </div>
  );
};
