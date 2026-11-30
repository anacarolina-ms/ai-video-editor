import React from "react";
import {
  Img,
  OffthreadVideo,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { VisualCueProp } from "../types";

interface FloatingOverlayProps {
  cue: VisualCueProp;
  durationFrames: number;
}

/**
 * Floating Picture-in-Picture & Meme overlay layer.
 * Enters with a smooth spring pop (scale 0 -> 1) and crisp rounded-xl + white border styling.
 */
export const FloatingOverlay: React.FC<FloatingOverlayProps> = ({
  cue,
  durationFrames,
}) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const isVertical = height > width;

  const isFullscreen = cue.mode === "fullscreen";
  const animatePop = cue.animatePop !== false && !isFullscreen;
  const borderStyle = isFullscreen ? "none" : cue.borderStyle || "white_rounded";
  const baseOpacity = cue.opacity ?? 1.0;

  // Smooth spring pop-in (scale 0 -> 1)
  const popIn = animatePop
    ? spring({
        frame,
        fps,
        config: { damping: 14, stiffness: 185, mass: 0.72 },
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
  const opacityAnim = baseOpacity * (animatePop ? Math.min(1, popIn * 1.4) : 1) * exitProgress;
  const floatY = !isFullscreen ? Math.sin(frame / 16) * 3 : 0;

  const mediaStyle: React.CSSProperties = {
    width: "100%",
    height: "100%",
    objectFit: isFullscreen || borderStyle !== "none" ? "cover" : "contain",
    display: "block",
  };

  const marginX = isVertical ? 40 : 56;
  const marginTop = isVertical ? 120 : 52;
  const marginBottom = isVertical ? 320 : 120;

  let containerStyle: React.CSSProperties = {
    position: "absolute",
    inset: 0,
    display: "flex",
    alignItems: "center",
    justifyContent: "center",
    pointerEvents: "none",
    opacity: opacityAnim,
  };

  if (cue.mode === "pip_top_right") {
    const boxW = Math.round(width * Math.min(0.44, Math.max(0.2, cue.scale || 0.3)));
    containerStyle = {
      position: "absolute",
      top: marginTop,
      right: marginX,
      width: boxW,
      height: Math.round(boxW * 0.75),
      pointerEvents: "none",
    };
  } else if (cue.mode === "pip_top_left") {
    const boxW = Math.round(width * Math.min(0.44, Math.max(0.2, cue.scale || 0.3)));
    containerStyle = {
      position: "absolute",
      top: marginTop,
      left: marginX,
      width: boxW,
      height: Math.round(boxW * 0.75),
      pointerEvents: "none",
    };
  } else if (cue.mode === "pip_bottom_right") {
    const boxW = Math.round(width * Math.min(0.44, Math.max(0.2, cue.scale || 0.3)));
    containerStyle = {
      position: "absolute",
      bottom: marginBottom,
      right: marginX,
      width: boxW,
      height: Math.round(boxW * 0.75),
      pointerEvents: "none",
    };
  } else if (cue.mode === "pip_bottom_left") {
    const boxW = Math.round(width * Math.min(0.44, Math.max(0.2, cue.scale || 0.3)));
    containerStyle = {
      position: "absolute",
      bottom: marginBottom,
      left: marginX,
      width: boxW,
      height: Math.round(boxW * 0.75),
      pointerEvents: "none",
    };
  } else if (cue.mode === "top_overlay") {
    const boxW = Math.round(width * Math.min(0.68, Math.max(0.24, cue.scale || 0.38)));
    containerStyle = {
      position: "absolute",
      left: Math.round((width - boxW) / 2),
      top: marginTop,
      width: boxW,
      height: Math.round(boxW * 0.68),
      pointerEvents: "none",
    };
  } else if (cue.mode === "bottom_overlay") {
    const boxW = Math.round(width * Math.min(0.68, Math.max(0.24, cue.scale || 0.38)));
    containerStyle = {
      position: "absolute",
      left: Math.round((width - boxW) / 2),
      bottom: marginBottom,
      width: boxW,
      height: Math.round(boxW * 0.68),
      pointerEvents: "none",
    };
  } else if (cue.mode === "center_overlay") {
    const boxW = Math.round(width * Math.min(0.66, Math.max(0.22, cue.scale || 0.38)));
    containerStyle = {
      position: "absolute",
      left: Math.round((width - boxW) / 2),
      top: Math.round(height * (isVertical ? 0.2 : 0.16)),
      width: boxW,
      height: Math.round(height * 0.38),
      pointerEvents: "none",
    };
  }

  let frameStyle: React.CSSProperties = {
    width: "100%",
    height: "100%",
    overflow: "hidden",
    opacity: opacityAnim,
    transform: `translateY(${floatY.toFixed(2)}px) scale(${scaleAnim.toFixed(4)})`,
    transformOrigin: "center center",
  };

  if (borderStyle === "white_rounded") {
    frameStyle = {
      ...frameStyle,
      borderRadius: 14, // rounded-xl
      border: "2px solid rgba(255, 255, 255, 0.96)", // border-2 border-white
      boxShadow: "0 18px 44px rgba(0, 0, 0, 0.48), 0 0 0 1px rgba(0, 0, 0, 0.12)",
      backgroundColor: "rgba(15, 23, 42, 0.35)",
    };
  } else if (borderStyle === "glass") {
    frameStyle = {
      ...frameStyle,
      borderRadius: 16,
      border: "2px solid rgba(255, 255, 255, 0.38)",
      boxShadow: "0 18px 44px rgba(0, 0, 0, 0.42)",
      backdropFilter: "blur(10px)",
      WebkitBackdropFilter: "blur(10px)",
      backgroundColor: "rgba(15, 23, 42, 0.45)",
    };
  }

  if (isFullscreen) {
    return (
      <div style={containerStyle}>
        {cue.kind === "video" ? (
          <OffthreadVideo src={cue.url} muted style={mediaStyle} />
        ) : (
          <Img src={cue.url} style={mediaStyle} />
        )}
      </div>
    );
  }

  return (
    <div style={containerStyle}>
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
