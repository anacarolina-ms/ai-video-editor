import React from "react";
import {
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { BRAND_PALETTE, IntroCardProp } from "../types";

interface TerminalIntroProps {
  config: IntroCardProp;
}

export const TerminalIntro: React.FC<TerminalIntroProps> = ({ config }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();

  const totalFrames = Math.max(1, Math.round(config.durationSec * fps));
  const isVertical = height > width;
  const isLight = config.style === "terminal_light";

  // Smooth spring entrance and crisp fade-out on the last 10 frames
  const enterProgress = spring({
    frame,
    fps,
    config: { damping: 16, stiffness: 140, mass: 0.8 },
  });
  const exitOpacity = interpolate(
    frame,
    [Math.max(0, totalFrames - 10), totalFrames],
    [1, 0],
    { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
  );

  const scale = interpolate(enterProgress, [0, 1], [0.92, 1]);
  const translateY = interpolate(enterProgress, [0, 1], [24, 0]);

  // Clean text: remove any leading ">" so stdout looks like shell script output
  const cleanText = config.text.trim().replace(/^>\s*/, "");
  const typingStartFrame = Math.round(fps * 0.25);
  const typingDurationFrames = Math.max(
    1,
    Math.round(totalFrames * 0.62) - typingStartFrame
  );
  const typedCount = Math.floor(
    interpolate(
      frame,
      [typingStartFrame, typingStartFrame + typingDurationFrames],
      [0, cleanText.length],
      { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
    )
  );
  const visibleText = cleanText.slice(0, typedCount);

  // Blinking cursor every ~0.4s
  const showCursor = Math.floor(frame / Math.max(1, Math.round(fps * 0.35))) % 2 === 0;

  const boxBg = isLight
    ? "rgba(248, 250, 252, 0.78)"
    : "rgba(15, 23, 42, 0.72)";
  const headerBg = isLight
    ? "rgba(226, 232, 240, 0.85)"
    : "rgba(30, 41, 59, 0.85)";
  const borderColor = isLight
    ? "rgba(148, 163, 184, 0.55)"
    : "rgba(76, 201, 240, 0.45)";
  const cmdColor = isLight ? "#0F172A" : BRAND_PALETTE.blue;
  const outputColor = isLight ? "#1E293B" : "#F8FAFC";
  const mutedColor = isLight ? "#64748B" : "#94A3B8";

  const boxWidth = isVertical ? Math.round(width * 0.88) : Math.round(width * 0.56);
  const fontSize = isVertical ? 28 : 30;
  const outputFontSize = isVertical ? 26 : 28;

  return (
    <div
      style={{
        position: "absolute",
        inset: 0,
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        pointerEvents: "none",
        opacity: enterProgress * exitOpacity,
      }}
    >
      <div
        style={{
          width: boxWidth,
          borderRadius: 18,
          overflow: "hidden",
          backgroundColor: boxBg,
          backdropFilter: "blur(14px)",
          WebkitBackdropFilter: "blur(14px)",
          border: `2px solid ${borderColor}`,
          boxShadow: "0 24px 60px rgba(0, 0, 0, 0.45)",
          transform: `translateY(${translateY}px) scale(${scale})`,
          fontFamily: "'JetBrains Mono', monospace",
        }}
      >
        {/* Top window bar */}
        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            padding: "14px 20px",
            backgroundColor: headerBg,
            borderBottom: `1px solid ${borderColor}`,
          }}
        >
          <div style={{ display: "flex", gap: 10 }}>
            <div
              style={{
                width: 14,
                height: 14,
                borderRadius: "50%",
                backgroundColor: BRAND_PALETTE.pink,
              }}
            />
            <div
              style={{
                width: 14,
                height: 14,
                borderRadius: "50%",
                backgroundColor: BRAND_PALETTE.orange,
              }}
            />
            <div
              style={{
                width: 14,
                height: 14,
                borderRadius: "50%",
                backgroundColor: BRAND_PALETTE.blue,
              }}
            />
          </div>
          <span
            style={{
              fontSize: 18,
              color: mutedColor,
              letterSpacing: "0.04em",
            }}
          >
            {config.brandHandle} — bash
          </span>
          <div style={{ width: 52 }} />
        </div>

        {/* Terminal body (left-aligned stdout style) */}
        <div
          style={{
            padding: "26px 28px 32px 28px",
            display: "flex",
            flexDirection: "column",
            alignItems: "flex-start",
            gap: 14,
            textAlign: "left",
          }}
        >
          <div style={{ fontSize, fontWeight: 500, color: cmdColor }}>
            <span style={{ color: BRAND_PALETTE.pink }}>$</span>{" "}
            {config.brandHandle}:~ ./start_video.sh
          </div>

          <div
            style={{
              fontSize: outputFontSize,
              lineHeight: 1.45,
              color: outputColor,
              minHeight: Math.round(outputFontSize * 2.2),
              width: "100%",
              wordBreak: "break-word",
            }}
          >
            {visibleText}
            <span
              style={{
                display: "inline-block",
                width: 14,
                height: outputFontSize * 0.95,
                marginLeft: 4,
                verticalAlign: "middle",
                backgroundColor: BRAND_PALETTE.pink,
                opacity: showCursor ? 1 : 0,
              }}
            />
          </div>
        </div>
      </div>
    </div>
  );
};
