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
}

/**
 * Floating Picture-in-Picture, Meme & Collage Sticker overlay layer.
 * Shrink-wraps to the exact media aspect ratio so borders and shadows hug the
 * image/GIF tightly with zero invisible padding or unintended rotation.
 */
export const FloatingOverlay: React.FC<FloatingOverlayProps> = ({
  cue,
  durationFrames,
  framedCard,
}) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const isVertical = height > width;

  const isFullscreen = cue.mode === "fullscreen";
  const isSideCollage =
    cue.mode === "side_left_upper" ||
    cue.mode === "side_right_upper" ||
    cue.mode === "side_left_lower" ||
    cue.mode === "side_right_lower";
  const animatePop = cue.animatePop !== false && !isFullscreen;
  const borderStyle = isFullscreen ? "none" : cue.borderStyle || "none";
  const isCollageSticker = borderStyle === "collage_sticker";
  const baseOpacity = cue.opacity ?? 1.0;

  // Smooth spring pop-in (scale 0 -> 1); collage stickers use snappier spring
  const popIn = animatePop
    ? spring({
        frame,
        fps,
        config: isCollageSticker
          ? { damping: 12, mass: 0.5, stiffness: 100 }
          : { damping: 14, stiffness: 185, mass: 0.72 },
      })
    : 1;

  // Crisp exit over the last 6 frames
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
    return (
      <div
        style={{
          position: "absolute",
          inset: 0,
          pointerEvents: "none",
          opacity: opacityAnim,
        }}
      >
        {cue.kind === "video" ? (
          <OffthreadVideo
            src={cue.url}
            muted
            style={{ width: "100%", height: "100%", objectFit: "cover", display: "block" }}
          />
        ) : (
          <Img
            src={cue.url}
            style={{ width: "100%", height: "100%", objectFit: "cover", display: "block" }}
          />
        )}
      </div>
    );
  }

  const marginX = isVertical ? 32 : 48;
  const marginTop = isVertical ? 96 : 48;
  const marginBottom = isVertical ? 260 : 100;

  let maxBoxW = Math.round(width * Math.min(0.45, Math.max(0.22, cue.scale || 0.38)));
  let maxBoxH = Math.round(maxBoxW * 0.95);
  let anchorStyle: React.CSSProperties = {
    position: "absolute",
    inset: 0,
    display: "flex",
    alignItems: "center",
    justifyContent: "center",
    pointerEvents: "none",
  };

  if (cue.mode === "pip_top_right") {
    anchorStyle = {
      position: "absolute",
      top: marginTop,
      right: marginX,
      display: "flex",
      alignItems: "flex-start",
      justifyContent: "flex-end",
      pointerEvents: "none",
    };
  } else if (cue.mode === "pip_top_left") {
    anchorStyle = {
      position: "absolute",
      top: marginTop,
      left: marginX,
      display: "flex",
      alignItems: "flex-start",
      justifyContent: "flex-start",
      pointerEvents: "none",
    };
  } else if (cue.mode === "pip_bottom_right") {
    anchorStyle = {
      position: "absolute",
      bottom: marginBottom,
      right: marginX,
      display: "flex",
      alignItems: "flex-end",
      justifyContent: "flex-end",
      pointerEvents: "none",
    };
  } else if (cue.mode === "pip_bottom_left") {
    anchorStyle = {
      position: "absolute",
      bottom: marginBottom,
      left: marginX,
      display: "flex",
      alignItems: "flex-end",
      justifyContent: "flex-start",
      pointerEvents: "none",
    };
  } else if (cue.mode === "side_left_upper") {
    maxBoxW = Math.round(width * Math.min(0.44, Math.max(0.2, cue.scale || 0.34)));
    maxBoxH = maxBoxW;
    anchorStyle = {
      position: "absolute",
      top: Math.round(height * (isVertical ? 0.19 : 0.12)),
      left: isVertical ? 28 : 48,
      display: "flex",
      alignItems: "flex-start",
      justifyContent: "flex-start",
      pointerEvents: "none",
    };
  } else if (cue.mode === "side_right_upper") {
    maxBoxW = Math.round(width * Math.min(0.44, Math.max(0.2, cue.scale || 0.34)));
    maxBoxH = maxBoxW;
    anchorStyle = {
      position: "absolute",
      top: Math.round(height * (isVertical ? 0.19 : 0.12)),
      right: isVertical ? 28 : 48,
      display: "flex",
      alignItems: "flex-start",
      justifyContent: "flex-end",
      pointerEvents: "none",
    };
  } else if (cue.mode === "side_left_lower") {
    maxBoxW = Math.round(width * Math.min(0.44, Math.max(0.2, cue.scale || 0.34)));
    maxBoxH = maxBoxW;
    anchorStyle = {
      position: "absolute",
      bottom: Math.round(height * (isVertical ? 0.17 : 0.12)),
      left: isVertical ? 28 : 48,
      display: "flex",
      alignItems: "flex-end",
      justifyContent: "flex-start",
      pointerEvents: "none",
    };
  } else if (cue.mode === "side_right_lower") {
    maxBoxW = Math.round(width * Math.min(0.44, Math.max(0.2, cue.scale || 0.34)));
    maxBoxH = maxBoxW;
    anchorStyle = {
      position: "absolute",
      bottom: Math.round(height * (isVertical ? 0.17 : 0.12)),
      right: isVertical ? 28 : 48,
      display: "flex",
      alignItems: "flex-end",
      justifyContent: "flex-end",
      pointerEvents: "none",
    };
  } else if (cue.mode === "above_video") {
    const gap = isVertical ? 32 : 20;
    maxBoxW = Math.round(width * Math.min(0.76, Math.max(0.3, cue.scale || 0.56)));
    if (framedCard?.enabled) {
      const { cardTop } = computeFramedCardBounds(framedCard, width, height);
      maxBoxH = Math.max(160, cardTop - gap - 44);
      anchorStyle = {
        position: "absolute",
        left: 0,
        right: 0,
        bottom: height - cardTop + gap,
        display: "flex",
        alignItems: "flex-end",
        justifyContent: "center",
        pointerEvents: "none",
      };
    } else {
      maxBoxH = Math.round(height * 0.28);
      anchorStyle = {
        position: "absolute",
        left: 0,
        right: 0,
        top: marginTop,
        display: "flex",
        justifyContent: "center",
        pointerEvents: "none",
      };
    }
  } else if (cue.mode === "below_video") {
    const gap = isVertical ? 32 : 20;
    maxBoxW = Math.round(width * Math.min(0.76, Math.max(0.3, cue.scale || 0.56)));
    if (framedCard?.enabled) {
      const { cardBottom } = computeFramedCardBounds(framedCard, width, height);
      maxBoxH = Math.max(160, height - cardBottom - gap - 44);
      anchorStyle = {
        position: "absolute",
        left: 0,
        right: 0,
        top: cardBottom + gap,
        display: "flex",
        alignItems: "flex-start",
        justifyContent: "center",
        pointerEvents: "none",
      };
    } else {
      maxBoxH = Math.round(height * 0.28);
      anchorStyle = {
        position: "absolute",
        left: 0,
        right: 0,
        bottom: marginBottom,
        display: "flex",
        justifyContent: "center",
        pointerEvents: "none",
      };
    }
  } else if (cue.mode === "top_overlay") {
    maxBoxW = Math.round(width * Math.min(0.68, Math.max(0.24, cue.scale || 0.38)));
    maxBoxH = Math.round(maxBoxW * 0.72);
    anchorStyle = {
      position: "absolute",
      left: 0,
      right: 0,
      top: marginTop,
      display: "flex",
      justifyContent: "center",
      pointerEvents: "none",
    };
  } else if (cue.mode === "bottom_overlay") {
    maxBoxW = Math.round(width * Math.min(0.68, Math.max(0.24, cue.scale || 0.38)));
    maxBoxH = Math.round(maxBoxW * 0.72);
    anchorStyle = {
      position: "absolute",
      left: 0,
      right: 0,
      bottom: marginBottom,
      display: "flex",
      justifyContent: "center",
      pointerEvents: "none",
    };
  } else if (cue.mode === "center_overlay") {
    maxBoxW = Math.round(width * Math.min(0.66, Math.max(0.22, cue.scale || 0.38)));
    maxBoxH = Math.round(height * 0.38);
    anchorStyle = {
      position: "absolute",
      left: 0,
      right: 0,
      top: Math.round(height * (isVertical ? 0.2 : 0.16)),
      display: "flex",
      justifyContent: "center",
      pointerEvents: "none",
    };
  }

  // Shrink-to-fit wrapper: matches the exact rendered dimensions of the image/video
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
  } else if (borderStyle === "collage_sticker") {
    // drop-shadow follows the exact visible pixels/alpha of the media (sharp corners, zero invisible box)
    frameStyle = {
      ...frameStyle,
      filter: "drop-shadow(0 10px 20px rgba(0, 0, 0, 0.28))",
    };
  } else if (borderStyle === "none") {
    frameStyle = {
      ...frameStyle,
      filter: "drop-shadow(0 8px 18px rgba(0, 0, 0, 0.24))",
    };
  }

  return (
    <div style={anchorStyle}>
      <div style={frameStyle}>
        {cue.kind === "video" ? (
          <OffthreadVideo src={cue.url} muted style={mediaStyle} />
        ) : (
          <Img src={cue.url} style={mediaStyle} />
        )}
      </div>
    </div>
  );
};
