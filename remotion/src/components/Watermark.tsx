import React from "react";
import { interpolate, useCurrentFrame, useVideoConfig } from "remotion";

interface WatermarkProps {
  text: string;
  durationFrames: number;
}

export const Watermark: React.FC<WatermarkProps> = ({ text, durationFrames }) => {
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
          fontSize: isVertical ? 54 : 58,
          color: "#FFFFFF",
          letterSpacing: "0.06em",
          textShadow: "0 3px 12px rgba(0, 0, 0, 0.45)",
        }}
      >
        {text}
      </span>
    </div>
  );
};
