import React from "react";
import {
  interpolate,
  Sequence,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import {
  BRAND_PALETTE,
  TextOverlayProp,
  clampFontWeight,
} from "../types";

interface ImpactWordsProps {
  overlays: TextOverlayProp[];
  fontWeights?: Record<string, number[]>;
}

function resolveFontFamily(overlay: TextOverlayProp): string {
  if (overlay.fontName) {
    return `'${overlay.fontName}', 'Montserrat', sans-serif`;
  }
  switch (overlay.kind) {
    case "chapter_handwritten":
      return "'Caveat', 'Montserrat', cursive";
    case "irony_callout":
      return "'Playfair Display', Georgia, serif";
    case "timeskip_text":
      return "'JetBrains Mono', monospace";
    case "retro_pixel":
      return "'Press Start 2P', 'VT323', monospace";
    case "hook_headline":
      return "'Inter', 'Montserrat', Helvetica, Arial, sans-serif";
    case "impact_word":
    default:
      return "'Montserrat', sans-serif";
  }
}

const SingleOverlay: React.FC<{
  overlay: TextOverlayProp;
  durationFrames: number;
  fontWeights?: Record<string, number[]>;
}> = ({ overlay, durationFrames, fontWeights }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const isVertical = height > width;

  const enter = spring({
    frame,
    fps,
    config:
      overlay.kind === "impact_word"
        ? { damping: 12, stiffness: 240, mass: 0.6 }
        : { damping: 18, stiffness: 150, mass: 0.8 },
  });

  const exitOpacity = interpolate(
    frame,
    [Math.max(0, durationFrames - 8), durationFrames],
    [1, 0],
    { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
  );

  const color = BRAND_PALETTE[overlay.accentColor] || BRAND_PALETTE.blue;
  const isImpact = overlay.kind === "impact_word";
  const isHook = overlay.kind === "hook_headline";
  const isIrony = overlay.kind === "irony_callout";
  const isRetro = overlay.kind === "retro_pixel";

  const fontFamily = resolveFontFamily(overlay);
  const desiredWeight = isImpact ? 900 : isHook ? 800 : 700;
  const resolvedWeight = clampFontWeight(fontFamily, desiredWeight, fontWeights);

  let fontSize = isVertical ? 54 : 60;
  if (isImpact) {
    if (fontFamily.includes("Press Start 2P")) {
      fontSize = isVertical ? 54 : 64;
    } else if (fontFamily.includes("VT323")) {
      fontSize = isVertical ? 104 : 124;
    } else {
      fontSize = isVertical ? 94 : 112;
    }
  } else if (isHook) {
    fontSize = isVertical ? 60 : 56;
  } else if (isRetro) {
    fontSize = isVertical ? 40 : 48;
  } else if (overlay.kind === "chapter_handwritten") {
    fontSize = isVertical ? 70 : 78;
  }

  const positionStyle: React.CSSProperties = {
    position: "absolute",
    inset: 0,
    display: "flex",
    pointerEvents: "none",
    padding: isVertical ? "140px 64px" : "86px 110px",
  };

  switch (overlay.position) {
    case "top_left":
      positionStyle.alignItems = "flex-start";
      positionStyle.justifyContent = "flex-start";
      break;
    case "top_right":
      positionStyle.alignItems = "flex-start";
      positionStyle.justifyContent = "flex-end";
      break;
    case "center":
      positionStyle.alignItems = "center";
      positionStyle.justifyContent = "center";
      break;
    case "bottom":
      positionStyle.alignItems = "flex-end";
      positionStyle.justifyContent = "center";
      break;
    case "top":
    default:
      positionStyle.alignItems = "flex-start";
      positionStyle.justifyContent = "center";
      break;
  }

  const textShadow = overlay.outline
    ? "0 3px 0 #000, 0 -3px 0 #000, 3px 0 0 #000, -3px 0 0 #000"
    : "0 6px 24px rgba(0, 0, 0, 0.42)";

  const scale = isImpact
    ? interpolate(enter, [0, 1], [0.65, 1])
    : interpolate(enter, [0, 1], [0.92, 1]);

  return (
    <div style={{ ...positionStyle, opacity: enter * exitOpacity }}>
      <div
        style={{
          fontFamily,
          fontSize,
          fontWeight: resolvedWeight,
          fontStyle: isIrony ? "italic" : "normal",
          color,
          textAlign: "center",
          textTransform: isImpact ? "uppercase" : "none",
          letterSpacing: isImpact ? "0.03em" : isHook ? "-0.02em" : "0.01em",
          lineHeight: isHook ? 1.1 : 1.15,
          maxWidth: isHook ? "82%" : "88%",
          textShadow,
          transform: `scale(${scale})`,
        }}
      >
        {overlay.text}
      </div>
    </div>
  );
};

export const ImpactWords: React.FC<ImpactWordsProps> = ({
  overlays,
  fontWeights,
}) => {
  const { fps } = useVideoConfig();

  return (
    <>
      {overlays.map((overlay, idx) => {
        const from = Math.max(0, Math.round(overlay.startSec * fps));
        const durationInFrames = Math.max(
          1,
          Math.round((overlay.endSec - overlay.startSec) * fps)
        );
        return (
          <Sequence
            key={`overlay-${idx}-${from}`}
            from={from}
            durationInFrames={durationInFrames}
          >
            <SingleOverlay
              overlay={overlay}
              durationFrames={durationInFrames}
              fontWeights={fontWeights}
            />
          </Sequence>
        );
      })}
    </>
  );
};
