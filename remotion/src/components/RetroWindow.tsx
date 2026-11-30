import React from "react";
import {
  Audio,
  Sequence,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { BRAND_PALETTE, RetroWindowIcon, RetroWindowProp } from "../types";

interface RetroWindowsProps {
  windows: RetroWindowProp[];
  typingAudioUrl?: string;
}

const RetroDialogIcon: React.FC<{ icon: RetroWindowIcon; accent: string }> = ({
  icon,
  accent,
}) => {
  if (icon === "none") return null;

  if (icon === "error") {
    return (
      <svg width="42" height="42" viewBox="0 0 32 32" style={{ flexShrink: 0 }}>
        <circle cx="16" cy="16" r="14" fill="#D92D20" stroke="#111111" strokeWidth="2" />
        <path d="M11 11 L21 21 M21 11 L11 21" stroke="#FFFFFF" strokeWidth="3.2" strokeLinecap="square" />
      </svg>
    );
  }

  if (icon === "warning") {
    return (
      <svg width="42" height="42" viewBox="0 0 32 32" style={{ flexShrink: 0 }}>
        <polygon points="16,3 30,28 2,28" fill="#FACC15" stroke="#111111" strokeWidth="2" />
        <rect x="14.5" y="11" width="3" height="9" fill="#111111" />
        <rect x="14.5" y="22.5" width="3" height="3" fill="#111111" />
      </svg>
    );
  }

  if (icon === "terminal") {
    return (
      <svg width="42" height="42" viewBox="0 0 32 32" style={{ flexShrink: 0 }}>
        <rect x="2" y="4" width="28" height="24" rx="2" fill="#0F172A" stroke={accent} strokeWidth="2" />
        <path d="M8 12 L13 16 L8 20" fill="none" stroke={accent} strokeWidth="2.5" strokeLinecap="square" />
        <line x1="15" y1="20" x2="23" y2="20" stroke="#FFFFFF" strokeWidth="2.5" />
      </svg>
    );
  }

  // info
  return (
    <svg width="42" height="42" viewBox="0 0 32 32" style={{ flexShrink: 0 }}>
      <circle cx="16" cy="16" r="14" fill="#2563EB" stroke="#111111" strokeWidth="2" />
      <rect x="14.5" y="9" width="3" height="3" fill="#FFFFFF" />
      <rect x="14.5" y="14" width="3" height="9" fill="#FFFFFF" />
    </svg>
  );
};

const Win95Window: React.FC<{
  win: RetroWindowProp;
  visibleText: string;
  showCursor: boolean;
  boxWidth: number;
  accent: string;
}> = ({ win, visibleText, showCursor, boxWidth, accent }) => {
  return (
    <div
      style={{
        width: boxWidth,
        backgroundColor: "#C0C0C0",
        borderTop: "2px solid #FFFFFF",
        borderLeft: "2px solid #FFFFFF",
        borderRight: "2px solid #404040",
        borderBottom: "2px solid #404040",
        boxShadow: "inset 1px 1px 0 #DFDFDF, inset -1px -1px 0 #808080, 6px 6px 0 rgba(0,0,0,0.45)",
        fontFamily: "'JetBrains Mono', 'VT323', monospace",
        color: "#000000",
        padding: 3,
      }}
    >
      {/* Classic Win95/98 Title Bar */}
      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          padding: "6px 8px",
          background: "linear-gradient(90deg, #000080 0%, #1084D0 100%)",
          color: "#FFFFFF",
          fontWeight: 700,
          fontSize: 18,
          letterSpacing: "0.02em",
        }}
      >
        <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
          {win.title}
        </span>
        <div style={{ display: "flex", gap: 3, flexShrink: 0, marginLeft: 10 }}>
          {["_", "□", "×"].map((glyph) => (
            <div
              key={glyph}
              style={{
                width: 22,
                height: 20,
                backgroundColor: "#C0C0C0",
                color: "#000000",
                borderTop: "2px solid #FFFFFF",
                borderLeft: "2px solid #FFFFFF",
                borderRight: "2px solid #404040",
                borderBottom: "2px solid #404040",
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                fontSize: 14,
                fontWeight: 700,
                lineHeight: 1,
              }}
            >
              {glyph}
            </div>
          ))}
        </div>
      </div>

      {/* Body */}
      <div
        style={{
          padding: "18px 18px 14px 18px",
          display: "flex",
          alignItems: "flex-start",
          gap: 16,
        }}
      >
        <RetroDialogIcon icon={win.icon} accent={accent} />
        <div
          style={{
            fontSize: 22,
            lineHeight: 1.38,
            minHeight: 62,
            wordBreak: "break-word",
            flex: 1,
            textAlign: "left",
          }}
        >
          {visibleText}
          <span
            style={{
              display: "inline-block",
              width: 11,
              height: 22,
              marginLeft: 3,
              verticalAlign: "middle",
              backgroundColor: "#000080",
              opacity: showCursor ? 1 : 0,
            }}
          />
        </div>
      </div>

      {/* Classic Beveled OK Button */}
      <div style={{ display: "flex", justifyContent: "flex-end", padding: "0 18px 14px 18px" }}>
        <div
          style={{
            padding: "5px 26px",
            backgroundColor: "#C0C0C0",
            borderTop: "2px solid #FFFFFF",
            borderLeft: "2px solid #FFFFFF",
            borderRight: "2px solid #404040",
            borderBottom: "2px solid #404040",
            boxShadow: "0 0 0 1px #000000",
            fontSize: 16,
            fontWeight: 700,
            letterSpacing: "0.06em",
          }}
        >
          OK
        </div>
      </div>
    </div>
  );
};

const MacOsClassicWindow: React.FC<{
  win: RetroWindowProp;
  visibleText: string;
  showCursor: boolean;
  boxWidth: number;
  accent: string;
}> = ({ win, visibleText, showCursor, boxWidth, accent }) => {
  return (
    <div
      style={{
        width: boxWidth,
        backgroundColor: "#E8E8E8",
        border: "2px solid #111111",
        borderRadius: 4,
        boxShadow: "inset 1px 1px 0 #FFFFFF, inset -1px -1px 0 #999999, 6px 6px 0 rgba(0,0,0,0.42)",
        fontFamily: "'JetBrains Mono', monospace",
        color: "#111111",
        overflow: "hidden",
      }}
    >
      {/* Classic Platinum Pinstripe Title Bar */}
      <div
        style={{
          position: "relative",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          padding: "7px 12px",
          backgroundColor: "#DDDDDD",
          backgroundImage:
            "repeating-linear-gradient(0deg, #8A8A8A 0px, #8A8A8A 1px, transparent 1px, transparent 3px)",
          borderBottom: "2px solid #111111",
        }}
      >
        {/* Left square close box */}
        <div
          style={{
            position: "absolute",
            left: 10,
            width: 16,
            height: 16,
            backgroundColor: "#E8E8E8",
            border: "2px solid #111111",
            boxShadow: "inset 1px 1px 0 #FFFFFF",
          }}
        />
        <span
          style={{
            backgroundColor: "#E8E8E8",
            padding: "1px 12px",
            fontSize: 17,
            fontWeight: 700,
            color: "#111111",
            letterSpacing: "0.02em",
          }}
        >
          {win.title}
        </span>
      </div>

      {/* Inner Content Well */}
      <div
        style={{
          margin: 10,
          padding: "16px 18px",
          backgroundColor: "#FFFFFF",
          border: "1px solid #888888",
          boxShadow: "inset 1px 1px 0 #CCCCCC",
          display: "flex",
          alignItems: "flex-start",
          gap: 14,
        }}
      >
        <RetroDialogIcon icon={win.icon} accent={accent} />
        <div
          style={{
            fontSize: 21,
            lineHeight: 1.4,
            minHeight: 60,
            wordBreak: "break-word",
            flex: 1,
            textAlign: "left",
          }}
        >
          {visibleText}
          <span
            style={{
              display: "inline-block",
              width: 10,
              height: 22,
              marginLeft: 3,
              verticalAlign: "middle",
              backgroundColor: "#111111",
              opacity: showCursor ? 1 : 0,
            }}
          />
        </div>
      </div>
    </div>
  );
};

const RetroCliWindow: React.FC<{
  win: RetroWindowProp;
  visibleText: string;
  showCursor: boolean;
  boxWidth: number;
  accent: string;
}> = ({ win, visibleText, showCursor, boxWidth, accent }) => {
  return (
    <div
      style={{
        width: boxWidth,
        backgroundColor: "rgba(11, 16, 32, 0.92)",
        borderRadius: 12,
        border: `2px solid ${accent}`,
        boxShadow: `0 20px 50px rgba(0, 0, 0, 0.55), 0 0 24px ${accent}33`,
        backdropFilter: "blur(12px)",
        WebkitBackdropFilter: "blur(12px)",
        fontFamily: "'JetBrains Mono', monospace",
        overflow: "hidden",
      }}
    >
      {/* Header */}
      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          padding: "10px 14px",
          backgroundColor: "rgba(30, 41, 59, 0.9)",
          borderBottom: `1px solid ${accent}55`,
        }}
      >
        <div style={{ display: "flex", gap: 7 }}>
          <span style={{ width: 11, height: 11, borderRadius: "50%", backgroundColor: BRAND_PALETTE.pink }} />
          <span style={{ width: 11, height: 11, borderRadius: "50%", backgroundColor: BRAND_PALETTE.orange }} />
          <span style={{ width: 11, height: 11, borderRadius: "50%", backgroundColor: BRAND_PALETTE.blue }} />
        </div>
        <span style={{ fontSize: 15, color: "#CBD5E1", letterSpacing: "0.04em" }}>
          {win.title}
        </span>
        <div style={{ width: 38 }} />
      </div>

      {/* CLI Body */}
      <div
        style={{
          padding: "18px 20px 22px 20px",
          fontSize: 22,
          lineHeight: 1.42,
          color: "#F8FAFC",
          minHeight: 68,
          textAlign: "left",
          wordBreak: "break-word",
        }}
      >
        <span style={{ color: BRAND_PALETTE.pink, marginRight: 8 }}>$</span>
        {visibleText}
        <span
          style={{
            display: "inline-block",
            width: 11,
            height: 22,
            marginLeft: 4,
            verticalAlign: "middle",
            backgroundColor: accent,
            opacity: showCursor ? 1 : 0,
          }}
        />
      </div>
    </div>
  );
};

const SingleRetroWindow: React.FC<{
  win: RetroWindowProp;
  durationFrames: number;
  typingAudioUrl?: string;
}> = ({ win, durationFrames, typingAudioUrl }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const isVertical = height > width;

  // Crisp spring pop-in (scale 0 -> 1)
  const enterProgress = spring({
    frame,
    fps,
    config: { damping: 15, stiffness: 190, mass: 0.72 },
  });

  const exitFrames = Math.min(6, Math.max(2, Math.floor(durationFrames * 0.18)));
  const exitOpacity = interpolate(
    frame,
    [Math.max(0, durationFrames - exitFrames), durationFrames],
    [1, 0],
    { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
  );

  // Frame-by-frame string slice typing simulation
  const cleanText = win.text.trim();
  const typingStart = Math.min(4, Math.floor(durationFrames * 0.1));
  const typingEnd = Math.max(
    typingStart + 2,
    Math.round(durationFrames * 0.68)
  );
  const typedChars = Math.floor(
    interpolate(frame, [typingStart, typingEnd], [0, cleanText.length], {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
    })
  );
  const visibleText = cleanText.slice(0, typedChars);
  const showCursor = Math.floor(frame / Math.max(1, Math.round(fps * 0.3))) % 2 === 0;

  const accent = BRAND_PALETTE[win.accentColor] || BRAND_PALETTE.blue;
  const userScale = Math.max(0.5, Math.min(1.6, win.scale || 1.0));
  const boxWidth = isVertical ? Math.round(width * 0.78) : Math.round(width * 0.36);

  const containerStyle: React.CSSProperties = {
    position: "absolute",
    inset: 0,
    display: "flex",
    pointerEvents: "none",
    padding: isVertical ? "140px 44px 300px 44px" : "60px 72px 120px 72px",
    opacity: Math.min(1, enterProgress * 1.4) * exitOpacity,
  };

  switch (win.position) {
    case "top_left":
      containerStyle.alignItems = "flex-start";
      containerStyle.justifyContent = "flex-start";
      break;
    case "top_right":
      containerStyle.alignItems = "flex-start";
      containerStyle.justifyContent = "flex-end";
      break;
    case "bottom_left":
      containerStyle.alignItems = "flex-end";
      containerStyle.justifyContent = "flex-start";
      break;
    case "bottom_right":
      containerStyle.alignItems = "flex-end";
      containerStyle.justifyContent = "flex-end";
      break;
    case "center":
      containerStyle.alignItems = "center";
      containerStyle.justifyContent = "center";
      break;
    case "top":
    default:
      containerStyle.alignItems = "flex-start";
      containerStyle.justifyContent = "center";
      break;
  }

  const typingDurationFrames = Math.max(1, typingEnd - typingStart);

  return (
    <>
      {typingAudioUrl && typingDurationFrames > 1 && (
        <Sequence from={typingStart} durationInFrames={typingDurationFrames}>
          <Audio
            src={typingAudioUrl}
            endAt={typingDurationFrames}
            volume={(f) =>
              interpolate(
                f,
                [Math.max(0, typingDurationFrames - 4), typingDurationFrames],
                [0.35, 0],
                { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
              )
            }
          />
        </Sequence>
      )}
      <div style={containerStyle}>
        <div
          style={{
            transform: `scale(${(enterProgress * userScale).toFixed(4)})`,
            transformOrigin: "center center",
          }}
        >
          {win.style === "macos_classic" ? (
            <MacOsClassicWindow
              win={win}
              visibleText={visibleText}
              showCursor={showCursor}
              boxWidth={boxWidth}
              accent={accent}
            />
          ) : win.style === "retro_cli" ? (
            <RetroCliWindow
              win={win}
              visibleText={visibleText}
              showCursor={showCursor}
              boxWidth={boxWidth}
              accent={accent}
            />
          ) : (
            <Win95Window
              win={win}
              visibleText={visibleText}
              showCursor={showCursor}
              boxWidth={boxWidth}
              accent={accent}
            />
          )}
        </div>
      </div>
    </>
  );
};

export const RetroWindows: React.FC<RetroWindowsProps> = ({
  windows,
  typingAudioUrl,
}) => {
  const { fps } = useVideoConfig();

  return (
    <>
      {windows.map((win, idx) => {
        const from = Math.max(0, Math.round(win.startSec * fps));
        const durationInFrames = Math.max(
          1,
          Math.round((win.endSec - win.startSec) * fps)
        );
        return (
          <Sequence
            key={`retro-win-${idx}-${from}`}
            from={from}
            durationInFrames={durationInFrames}
          >
            <SingleRetroWindow
              win={win}
              durationFrames={durationInFrames}
              typingAudioUrl={typingAudioUrl}
            />
          </Sequence>
        );
      })}
    </>
  );
};
