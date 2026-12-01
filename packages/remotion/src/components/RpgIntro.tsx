import React from "react";
import {
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { BRAND_PALETTE, IntroCardProp } from "../types";

interface RpgIntroProps {
  config: IntroCardProp;
}

export const RpgIntro: React.FC<RpgIntroProps> = ({ config }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();

  const totalFrames = Math.max(1, Math.round(config.durationSec * fps));
  const isVertical = height > width;
  const isCream = config.style === "rpg_cream";

  const enterProgress = spring({
    frame,
    fps,
    config: { damping: 18, stiffness: 160, mass: 0.7 },
  });
  const exitOpacity = interpolate(
    frame,
    [Math.max(0, totalFrames - 10), totalFrames],
    [1, 0],
    { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
  );

  const cleanText = config.text.trim().replace(/^>\s*/, "");
  const typingStartFrame = Math.round(fps * 0.2);
  const typingDurationFrames = Math.max(
    1,
    Math.round(totalFrames * 0.65) - typingStartFrame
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
  const showTriangle = Math.floor(frame / Math.max(1, Math.round(fps * 0.35))) % 2 === 0;

  const bg = isCream ? "rgba(255, 248, 231, 0.90)" : "rgba(20, 24, 46, 0.88)";
  const textColor = isCream ? "#1E1B4B" : "#F8FAFC";
  const borderColor = isCream ? "#1E1B4B" : BRAND_PALETTE.purple;
  const accentColor = isCream ? BRAND_PALETTE.pink : BRAND_PALETTE.blue;

  const boxWidth = isVertical ? Math.round(width * 0.88) : Math.round(width * 0.6);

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
          padding: "28px 34px",
          backgroundColor: bg,
          border: `4px solid ${borderColor}`,
          boxShadow: `0 0 0 4px ${bg}, 0 0 0 8px ${accentColor}, 0 20px 50px rgba(0,0,0,0.45)`,
          transform: `scale(${interpolate(enterProgress, [0, 1], [0.9, 1])})`,
          fontFamily: "'VT323', 'Press Start 2P', monospace",
          textAlign: "left",
        }}
      >
        <div
          style={{
            fontSize: isVertical ? 24 : 26,
            color: accentColor,
            letterSpacing: "0.08em",
            marginBottom: 10,
            textTransform: "uppercase",
          }}
        >
          ★ QUEST LOG
        </div>
        <div
          style={{
            fontSize: isVertical ? 44 : 48,
            lineHeight: 1.2,
            color: textColor,
            minHeight: 96,
            wordBreak: "break-word",
          }}
        >
          {visibleText}
          <svg
            width={isVertical ? 18 : 20}
            height={isVertical ? 14 : 16}
            viewBox="0 0 12 9"
            style={{
              display: "inline-block",
              marginLeft: 10,
              verticalAlign: "baseline",
              opacity: showTriangle ? 1 : 0,
            }}
          >
            <polygon points="0,0 12,0 6,9" fill={accentColor} />
          </svg>
        </div>
      </div>
    </div>
  );
};
