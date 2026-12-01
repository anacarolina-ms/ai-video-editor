import React from "react";
import {
  Img,
  OffthreadVideo,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { FramedCardLayoutProp, MediaGridProp } from "../types";
import { computeFramedCardBounds } from "./FramedVideoCard";

interface MediaGridOverlayProps {
  grid: MediaGridProp;
  durationFrames: number;
  framedCard?: FramedCardLayoutProp;
}

/**
 * Centered multi-tile media grid (3x1, 1x3, 2x2, 3x3, etc.) supporting images, GIFs (as MP4)
 * and videos with crisp borders between tiles and staggered spring pop-in animation.
 */
export const MediaGridOverlay: React.FC<MediaGridOverlayProps> = ({
  grid,
  durationFrames,
  framedCard,
}) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const isVertical = height > width;

  const cols = Math.min(3, Math.max(1, Math.round(grid.columns || 3)));
  const rows = Math.min(3, Math.max(1, Math.round(grid.rows || 1)));
  const gap = Math.min(32, Math.max(0, Math.round(grid.gap ?? 12)));
  const scaleRatio = Math.min(0.96, Math.max(0.35, grid.scaleRatio || 0.84));
  const items = grid.items.slice(0, cols * rows);
  if (items.length === 0) return null;

  // Crisp fade-out over the last 6 frames
  const exitFrames = Math.min(6, Math.max(2, Math.floor(durationFrames * 0.18)));
  const exitOpacity = interpolate(
    frame,
    [Math.max(0, durationFrames - exitFrames), durationFrames],
    [1, 0],
    { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
  );

  // Determine available bounding box based on position & active framedCard
  let maxGridW = Math.round(width * scaleRatio);
  let maxGridH = Math.round(height * (isVertical ? 0.62 : 0.72));
  let anchorStyle: React.CSSProperties = {
    position: "absolute",
    inset: 0,
    display: "flex",
    alignItems: "center",
    justifyContent: "center",
    pointerEvents: "none",
    opacity: exitOpacity,
  };

  if (grid.position === "above_video") {
    const edgeGap = isVertical ? 28 : 18;
    if (framedCard?.enabled) {
      const { cardTop } = computeFramedCardBounds(framedCard, width, height);
      maxGridH = Math.max(140, cardTop - edgeGap - 44);
      anchorStyle = {
        ...anchorStyle,
        inset: undefined,
        left: 0,
        right: 0,
        bottom: height - cardTop + edgeGap,
        alignItems: "flex-end",
      };
    } else {
      maxGridH = Math.round(height * 0.28);
      anchorStyle = {
        ...anchorStyle,
        inset: undefined,
        left: 0,
        right: 0,
        top: isVertical ? 96 : 48,
        alignItems: "flex-start",
      };
    }
  } else if (grid.position === "below_video") {
    const edgeGap = isVertical ? 28 : 18;
    if (framedCard?.enabled) {
      const { cardBottom } = computeFramedCardBounds(framedCard, width, height);
      maxGridH = Math.max(140, height - cardBottom - edgeGap - 44);
      anchorStyle = {
        ...anchorStyle,
        inset: undefined,
        left: 0,
        right: 0,
        top: cardBottom + edgeGap,
        alignItems: "flex-start",
      };
    } else {
      maxGridH = Math.round(height * 0.28);
      anchorStyle = {
        ...anchorStyle,
        inset: undefined,
        left: 0,
        right: 0,
        bottom: isVertical ? 260 : 100,
        alignItems: "flex-end",
      };
    }
  } else if (grid.position === "top") {
    maxGridH = Math.round(height * 0.34);
    anchorStyle = {
      ...anchorStyle,
      inset: undefined,
      left: 0,
      right: 0,
      top: isVertical ? 110 : 52,
      alignItems: "flex-start",
    };
  } else if (grid.position === "bottom") {
    maxGridH = Math.round(height * 0.34);
    anchorStyle = {
      ...anchorStyle,
      inset: undefined,
      left: 0,
      right: 0,
      bottom: isVertical ? 260 : 100,
      alignItems: "flex-end",
    };
  }

  // Compute uniform square-ish tile size so 3x1, 1x3, 2x2, 3x3 all look balanced and never overflow
  const maxTileW = Math.floor((maxGridW - gap * (cols - 1)) / cols);
  const maxTileH = Math.floor((maxGridH - gap * (rows - 1)) / rows);
  const tileSize = Math.max(80, Math.min(maxTileW, maxTileH));

  // For single-column vertical grids (1x2, 1x3), allow slightly wider 4:3 tiles if space permits
  const tileW =
    cols === 1 && rows >= 2
      ? Math.min(maxTileW, Math.round(tileSize * 1.45))
      : tileSize;
  const tileH = tileSize;

  const borderStyle = grid.borderStyle || "none";

  return (
    <div style={anchorStyle}>
      <div
        style={{
          display: "grid",
          gridTemplateColumns: `repeat(${cols}, ${tileW}px)`,
          gridTemplateRows: `repeat(${rows}, ${tileH}px)`,
          gap,
        }}
      >
        {items.map((item, idx) => {
          const delayFrames = grid.staggerPop ? idx * 3 : 0;
          const pop = spring({
            frame: Math.max(0, frame - delayFrames),
            fps,
            config: { damping: 14, stiffness: 185, mass: 0.65 },
          });

          const tileStyle: React.CSSProperties = {
            width: tileW,
            height: tileH,
            overflow: "hidden",
            transform: `scale(${pop.toFixed(4)})`,
            opacity: Math.min(1, pop * 1.4),
            transformOrigin: "center center",
            backgroundColor: "#0F172A",
            borderRadius: borderStyle === "none" ? 0 : 14,
            border:
              borderStyle === "white_rounded"
                ? "2.5px solid rgba(255, 255, 255, 0.96)"
                : borderStyle === "dark_rounded"
                  ? "2.5px solid rgba(15, 23, 42, 0.92)"
                  : "none",
            boxShadow:
              borderStyle === "none"
                ? "0 8px 20px rgba(0, 0, 0, 0.25)"
                : "0 12px 28px rgba(0, 0, 0, 0.36)",
          };

          const mediaStyle: React.CSSProperties = {
            width: "100%",
            height: "100%",
            objectFit: "cover",
            display: "block",
          };

          return (
            <div key={`grid-cell-${idx}`} style={tileStyle}>
              {item.kind === "video" ? (
                <OffthreadVideo src={item.url} muted style={mediaStyle} />
              ) : (
                <Img src={item.url} style={mediaStyle} />
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
};
