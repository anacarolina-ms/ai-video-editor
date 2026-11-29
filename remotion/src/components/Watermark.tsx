import React from "react";
import { interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { clampFontWeight } from "../types";

interface WatermarkProps {
  text: string;
  durationFrames: number;
  fontWeights?: Record<string, number[]>;
}

export const Watermark: React.FC<WatermarkProps> = ({
  text,
  durationFrames,
  fontWeights,
}) => {
  const frame = useCurrentFrame();
  const { width, height } = useVideoConfig();
  const isVertical = height > width;

  if (!text.trim()) return null;

  const opacity = interpolate(
    frame,
    [0, 12, Math.max(13, durationFrames - 14), durationFrames],
    [0, 0.88, 0.88, 0],
    { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
  );

  return (
    <div
      style={{
        position: "absolute",
        left: isVertical ? 48 : 72,
        bottom: isVertical ? Math.round(height * 0.34) : Math.round(height * 0.14),
        pointerEvents: "none",
        opacity,
      }}
    >
      <span
        style={{
          fontFamily: "'VT323', monospace",
          fontSize: isVertical ? 58 : 64,
          fontWeight: clampFontWeight("'VT323', monospace", 400, fontWeights),
          color: "#FFFFFF",
          letterSpacing: "0.08em",
          textShadow: "0 0 14px rgba(255, 110, 199, 0.55), 0 3px 12px rgba(0, 0, 0, 0.55)",
        }}
      >
        {text}
      </span>
    </div>
  );
};
