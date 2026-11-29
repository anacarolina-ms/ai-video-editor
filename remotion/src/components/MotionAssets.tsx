import React from "react";
import {
  AbsoluteFill,
  Sequence,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { BRAND_PALETTE, MotionCueProp } from "../types";

interface MotionAssetsProps {
  cues: MotionCueProp[];
}

const DoodleArrowCurved: React.FC<{ color: string; progress: number }> = ({
  color,
  progress,
}) => {
  const pathLen = 280;
  const dashOffset = interpolate(progress, [0, 1], [pathLen, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const headOpacity = interpolate(progress, [0.65, 1], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  return (
    <svg width="240" height="160" viewBox="0 0 240 160" fill="none">
      <path
        d="M 24 128 C 68 38, 148 26, 206 86"
        stroke={color}
        strokeWidth="9"
        strokeLinecap="round"
        strokeDasharray={pathLen}
        strokeDashoffset={dashOffset}
      />
      <path
        d="M 184 56 L 210 90 L 170 96"
        stroke={color}
        strokeWidth="9"
        strokeLinecap="round"
        strokeLinejoin="round"
        opacity={headOpacity}
      />
    </svg>
  );
};

const DoodleCircleHighlight: React.FC<{ color: string; progress: number }> = ({
  color,
  progress,
}) => {
  const pathLen = 620;
  const dashOffset = interpolate(progress, [0, 1], [pathLen, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  return (
    <svg width="260" height="150" viewBox="0 0 260 150" fill="none">
      <path
        d="M 38 72 C 34 28, 128 14, 212 32 C 254 44, 246 112, 182 128 C 102 146, 18 118, 30 62 C 36 38, 92 22, 148 24"
        stroke={color}
        strokeWidth="8"
        strokeLinecap="round"
        strokeDasharray={pathLen}
        strokeDashoffset={dashOffset}
      />
    </svg>
  );
};

const DoodleUnderline: React.FC<{ color: string; progress: number }> = ({
  color,
  progress,
}) => {
  const pathLen = 300;
  const dash1 = interpolate(progress, [0, 0.75], [pathLen, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const dash2 = interpolate(progress, [0.3, 1], [pathLen, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  return (
    <svg width="300" height="56" viewBox="0 0 300 56" fill="none">
      <path
        d="M 12 24 Q 148 8, 286 22"
        stroke={color}
        strokeWidth="8"
        strokeLinecap="round"
        strokeDasharray={pathLen}
        strokeDashoffset={dash1}
      />
      <path
        d="M 34 40 Q 156 28, 266 38"
        stroke={color}
        strokeWidth="6"
        strokeLinecap="round"
        strokeDasharray={pathLen}
        strokeDashoffset={dash2}
        opacity={0.85}
      />
    </svg>
  );
};

const DoodleSparkles: React.FC<{ color: string; frame: number; fps: number }> = ({
  color,
  frame,
  fps,
}) => {
  const s1 = spring({ frame, fps, config: { damping: 12, stiffness: 200 } });
  const s2 = spring({
    frame: Math.max(0, frame - 5),
    fps,
    config: { damping: 12, stiffness: 200 },
  });
  const s3 = spring({
    frame: Math.max(0, frame - 10),
    fps,
    config: { damping: 12, stiffness: 200 },
  });
  const pulse = 1 + Math.sin(frame / 5) * 0.08;

  return (
    <svg width="180" height="150" viewBox="0 0 180 150" fill="none">
      <g transform={`translate(74 66) scale(${s1 * pulse})`}>
        <path
          d="M 0 -42 Q 6 -6 42 0 Q 6 6 0 42 Q -6 6 -42 0 Q -6 -6 0 -42 Z"
          fill={color}
        />
      </g>
      <g transform={`translate(136 36) scale(${s2 * pulse})`}>
        <path
          d="M 0 -22 Q 4 -4 22 0 Q 4 4 0 22 Q -4 4 -22 0 Q -4 -4 0 -22 Z"
          fill="#FFFFFF"
        />
      </g>
      <g transform={`translate(128 112) scale(${s3 * pulse})`}>
        <path
          d="M 0 -18 Q 3 -3 18 0 Q 3 3 0 18 Q -3 3 -18 0 Q -3 -3 0 -18 Z"
          fill={BRAND_PALETTE.pink}
        />
      </g>
    </svg>
  );
};

const StickerPixelHeart: React.FC<{ frame: number; fps: number }> = ({
  frame,
  fps,
}) => {
  const pop = spring({ frame, fps, config: { damping: 10, stiffness: 220 } });
  const beat = 1 + Math.sin(frame / 4) * 0.07;

  return (
    <svg
      width="140"
      height="128"
      viewBox="0 0 11 10"
      shapeRendering="crispEdges"
      style={{ transform: `scale(${pop * beat})` }}
    >
      {/* Outline */}
      <path
        d="M2 0h2v1h1v1h1V1h1V0h2v1h1v1h1v3h-1v1H9v1H8v1H7v1H6v1H5V9H4V8H3V7H2V6H1V5H0V2h1V1h1V0z"
        fill="#1E1B4B"
      />
      {/* Fill */}
      <path
        d="M2 1h2v1h1v1h1V2h1V1h2v1h1v3H9v1H8v1H7v1H6v1H5V8H4V7H3V6H2V5H1V2h1V1z"
        fill={BRAND_PALETTE.pink}
      />
      {/* Highlight */}
      <rect x="2" y="2" width="1" height="1" fill="#FFFFFF" />
      <rect x="3" y="2" width="1" height="1" fill="#FFD1EC" />
    </svg>
  );
};

const StickerPixelCoffee: React.FC<{ frame: number; fps: number }> = ({
  frame,
  fps,
}) => {
  const pop = spring({ frame, fps, config: { damping: 12, stiffness: 180 } });
  const steamOffset = Math.sin(frame / 5) * 0.5;

  return (
    <svg
      width="140"
      height="140"
      viewBox="0 0 14 14"
      shapeRendering="crispEdges"
      style={{ transform: `scale(${pop})` }}
    >
      {/* Animated Steam */}
      <g transform={`translate(0 ${steamOffset})`}>
        <rect x="4" y="1" width="1" height="2" fill="#FFFFFF" opacity={0.85} />
        <rect x="7" y="0" width="1" height="3" fill="#FFFFFF" opacity={0.75} />
        <rect x="9" y="1" width="1" height="2" fill="#FFFFFF" opacity={0.85} />
      </g>
      {/* Mug body */}
      <rect x="2" y="4" width="9" height="8" fill="#1E1B4B" />
      <rect x="3" y="5" width="7" height="6" fill="#F8FAFC" />
      <rect x="3" y="5" width="7" height="2" fill="#8B5A2B" />
      {/* Handle */}
      <rect x="11" y="5" width="2" height="5" fill="#1E1B4B" />
      <rect x="11" y="6" width="1" height="3" fill="#F8FAFC" />
      {/* Accent stripe */}
      <rect x="3" y="8" width="7" height="1" fill={BRAND_PALETTE.blue} />
    </svg>
  );
};

const StickerPixelStar: React.FC<{
  color: string;
  frame: number;
  fps: number;
}> = ({ color, frame, fps }) => {
  const pop = spring({ frame, fps, config: { damping: 10, stiffness: 200 } });
  const tilt = Math.sin(frame / 6) * 8;

  return (
    <svg
      width="136"
      height="136"
      viewBox="0 0 11 11"
      shapeRendering="crispEdges"
      style={{ transform: `scale(${pop}) rotate(${tilt}deg)` }}
    >
      <path
        d="M5 0h1v2h1v1h4v2H9v1H8v2h1v3H7v-1H6V9H5v1H4v1H2V8h1V6H2V5H0V3h4V2h1V0z"
        fill="#1E1B4B"
      />
      <path
        d="M5 1h1v2h1v1h3v1H8v1H7v2h1v2H7V9H6V8H5v1H4v1H3V8h1V6H3V5H1V4h3V3h1V1z"
        fill={color}
      />
      <rect x="5" y="3" width="1" height="1" fill="#FFFFFF" />
    </svg>
  );
};

const TimeskipCard: React.FC<{
  cue: MotionCueProp;
  durationFrames: number;
}> = ({ cue, durationFrames }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const isVertical = height > width;
  const isRpg = cue.kind === "timeskip_rpg";

  // Crisp shutter wipe in (first 7 frames) and out (last 7 frames)
  const wipeIn = spring({ frame, fps, config: { damping: 18, stiffness: 220 } });
  const wipeOut = interpolate(
    frame,
    [Math.max(0, durationFrames - 8), durationFrames],
    [1, 0],
    { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
  );
  const visibility = wipeIn * wipeOut;

  // Brief RGB glitch jitter on entrance (first 6 frames) and exit (last 6 frames)
  const isGlitching = frame < 6 || frame > durationFrames - 7;
  const glitchShift = isGlitching ? ((frame % 3) - 1) * 7 : 0;

  // Animated progress bar 0 -> 100%
  const progressPct = Math.round(
    interpolate(frame, [4, Math.max(10, durationFrames - 10)], [0, 100], {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
    })
  );
  const totalBlocks = 14;
  const filledBlocks = Math.round((progressPct / 100) * totalBlocks);

  const label = (cue.text || "alguns minutos depois...").trim();
  const typedCount = Math.floor(
    interpolate(
      frame,
      [5, Math.max(10, Math.round(durationFrames * 0.58))],
      [0, label.length],
      { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
    )
  );
  const visible = label.slice(0, typedCount);
  const blink = Math.floor(frame / Math.max(1, Math.round(fps * 0.3))) % 2 === 0;
  const accent = BRAND_PALETTE[cue.accentColor] || BRAND_PALETTE.blue;
  const secondary = isRpg ? BRAND_PALETTE.purple : BRAND_PALETTE.pink;

  // Animated retro perspective grid scroll
  const gridOffset = (frame * 2.5) % 48;

  return (
    <AbsoluteFill
      style={{
        backgroundColor: isRpg ? "rgba(12, 16, 36, 0.90)" : "rgba(8, 12, 24, 0.88)",
        backdropFilter: "blur(16px)",
        WebkitBackdropFilter: "blur(16px)",
        alignItems: "center",
        justifyContent: "center",
        opacity: visibility,
        overflow: "hidden",
      }}
    >
      {/* Subtle animated retro grid */}
      <AbsoluteFill
        style={{
          backgroundImage: `linear-gradient(${accent}22 1px, transparent 1px), linear-gradient(90deg, ${accent}22 1px, transparent 1px)`,
          backgroundSize: "48px 48px",
          backgroundPosition: `0px ${gridOffset}px`,
          opacity: 0.55,
        }}
      />

      {/* CRT scanlines */}
      <AbsoluteFill
        style={{
          backgroundImage:
            "repeating-linear-gradient(0deg, rgba(0,0,0,0.28) 0px, rgba(0,0,0,0.28) 2px, transparent 2px, transparent 5px)",
          pointerEvents: "none",
        }}
      />

      {/* Glitch accent bars on transition edges */}
      {isGlitching && (
        <>
          <div
            style={{
              position: "absolute",
              top: "26%",
              left: 0,
              right: 0,
              height: 6,
              backgroundColor: BRAND_PALETTE.pink,
              opacity: 0.75,
              transform: `translateX(${glitchShift * 3}px)`,
            }}
          />
          <div
            style={{
              position: "absolute",
              bottom: "28%",
              left: 0,
              right: 0,
              height: 4,
              backgroundColor: BRAND_PALETTE.blue,
              opacity: 0.75,
              transform: `translateX(${-glitchShift * 3}px)`,
            }}
          />
        </>
      )}

      {/* Main card */}
      <div
        style={{
          position: "relative",
          width: isVertical ? "86%" : "60%",
          padding: isRpg ? "34px 40px" : "30px 38px",
          borderRadius: isRpg ? 0 : 20,
          border: isRpg ? `4px solid ${secondary}` : `2px solid ${accent}`,
          boxShadow: isRpg
            ? `0 0 0 4px #0C1024, 0 0 0 8px ${accent}, 0 0 48px ${accent}44`
            : `0 24px 64px rgba(0,0,0,0.6), 0 0 36px ${accent}33`,
          backgroundColor: isRpg
            ? "rgba(20, 24, 52, 0.94)"
            : "rgba(15, 23, 42, 0.90)",
          fontFamily: isRpg ? "'VT323', monospace" : "'JetBrains Mono', monospace",
          textAlign: "left",
          transform: `translateX(${glitchShift}px) scale(${interpolate(wipeIn, [0, 1], [0.88, 1])})`,
        }}
      >
        {/* Top status strip */}
        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            marginBottom: 18,
            paddingBottom: 12,
            borderBottom: `1px solid ${accent}44`,
          }}
        >
          <div
            style={{
              display: "flex",
              alignItems: "center",
              gap: 10,
              fontSize: isRpg ? 28 : 20,
              color: accent,
              letterSpacing: "0.08em",
            }}
          >
            <span
              style={{
                display: "inline-block",
                width: 12,
                height: 12,
                borderRadius: isRpg ? 0 : "50%",
                backgroundColor: secondary,
                boxShadow: `0 0 12px ${secondary}`,
                opacity: blink ? 1 : 0.35,
              }}
            />
            {isRpg ? "★ STAGE TRANSITION" : "$ ./timeskip.sh --fast"}
          </div>
          <span
            style={{
              fontSize: isRpg ? 26 : 18,
              color: "#94A3B8",
              letterSpacing: "0.06em",
            }}
          >
            {String(progressPct).padStart(3, "0")}%
          </span>
        </div>

        {/* Typed main headline */}
        <div
          style={{
            fontSize: isRpg ? (isVertical ? 50 : 58) : isVertical ? 32 : 36,
            color: "#F8FAFC",
            lineHeight: 1.25,
            minHeight: isRpg ? 72 : 52,
            textShadow: `0 0 18px ${accent}55`,
          }}
        >
          {visible}
          {isRpg ? (
            <svg
              width={20}
              height={16}
              viewBox="0 0 12 9"
              style={{
                display: "inline-block",
                marginLeft: 10,
                verticalAlign: "baseline",
                opacity: blink ? 1 : 0,
              }}
            >
              <polygon points="0,0 12,0 6,9" fill={accent} />
            </svg>
          ) : (
            <span
              style={{
                display: "inline-block",
                width: 14,
                height: 30,
                marginLeft: 6,
                verticalAlign: "middle",
                backgroundColor: BRAND_PALETTE.pink,
                opacity: blink ? 1 : 0,
              }}
            />
          )}
        </div>

        {/* Animated neon progress bar */}
        <div style={{ marginTop: 22 }}>
          {isRpg ? (
            <div style={{ display: "flex", gap: 6 }}>
              {Array.from({ length: totalBlocks }).map((_, i) => (
                <div
                  key={i}
                  style={{
                    flex: 1,
                    height: 14,
                    backgroundColor:
                      i < filledBlocks
                        ? i % 2 === 0
                          ? accent
                          : secondary
                        : "rgba(148, 163, 184, 0.2)",
                    boxShadow:
                      i < filledBlocks ? `0 0 10px ${accent}88` : "none",
                  }}
                />
              ))}
            </div>
          ) : (
            <div
              style={{
                width: "100%",
                height: 10,
                borderRadius: 999,
                backgroundColor: "rgba(148, 163, 184, 0.22)",
                overflow: "hidden",
              }}
            >
              <div
                style={{
                  width: `${progressPct}%`,
                  height: "100%",
                  borderRadius: 999,
                  background: `linear-gradient(90deg, ${accent}, ${secondary})`,
                  boxShadow: `0 0 16px ${secondary}88`,
                }}
              />
            </div>
          )}
        </div>
      </div>
    </AbsoluteFill>
  );
};

const SingleMotionAsset: React.FC<{
  cue: MotionCueProp;
  durationFrames: number;
}> = ({ cue, durationFrames }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const isVertical = height > width;

  if (cue.kind === "timeskip_terminal" || cue.kind === "timeskip_rpg") {
    return <TimeskipCard cue={cue} durationFrames={durationFrames} />;
  }

  const drawProgress = spring({
    frame,
    fps,
    config: { damping: 18, stiffness: 120, mass: 0.9 },
  });
  const exitOpacity = interpolate(
    frame,
    [Math.max(0, durationFrames - 8), durationFrames],
    [1, 0],
    { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
  );

  const color = BRAND_PALETTE[cue.accentColor] || BRAND_PALETTE.blue;
  const scale = Math.max(0.4, Math.min(2.0, cue.scale || 1.0));

  const containerStyle: React.CSSProperties = {
    position: "absolute",
    inset: 0,
    display: "flex",
    pointerEvents: "none",
    padding: isVertical ? "150px 56px" : "76px 96px",
    opacity: exitOpacity,
  };

  switch (cue.position) {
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

  let graphic: React.ReactNode = null;
  switch (cue.kind) {
    case "doodle_arrow_curved":
      graphic = <DoodleArrowCurved color={color} progress={drawProgress} />;
      break;
    case "doodle_circle_highlight":
      graphic = <DoodleCircleHighlight color={color} progress={drawProgress} />;
      break;
    case "doodle_underline":
      graphic = <DoodleUnderline color={color} progress={drawProgress} />;
      break;
    case "doodle_sparkles":
      graphic = <DoodleSparkles color={color} frame={frame} fps={fps} />;
      break;
    case "sticker_pixel_heart":
      graphic = <StickerPixelHeart frame={frame} fps={fps} />;
      break;
    case "sticker_pixel_coffee":
      graphic = <StickerPixelCoffee frame={frame} fps={fps} />;
      break;
    case "sticker_pixel_star":
      graphic = <StickerPixelStar color={color} frame={frame} fps={fps} />;
      break;
  }

  return (
    <div style={containerStyle}>
      <div
        style={{
          transform: `scale(${scale})`,
          filter: "drop-shadow(0 8px 18px rgba(0,0,0,0.38))",
        }}
      >
        {graphic}
      </div>
    </div>
  );
};

export const MotionAssets: React.FC<MotionAssetsProps> = ({ cues }) => {
  const { fps } = useVideoConfig();

  return (
    <>
      {cues.map((cue, idx) => {
        const from = Math.max(0, Math.round(cue.startSec * fps));
        const durationInFrames = Math.max(
          1,
          Math.round((cue.endSec - cue.startSec) * fps)
        );
        return (
          <Sequence
            key={`motion-${idx}-${from}`}
            from={from}
            durationInFrames={durationInFrames}
          >
            <SingleMotionAsset cue={cue} durationFrames={durationInFrames} />
          </Sequence>
        );
      })}
    </>
  );
};
