import React from "react";
import {
  AbsoluteFill,
  Easing,
  OffthreadVideo,
  interpolate,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { CameraCueProp, TimelineSegmentProp } from "../types";

const SNAP_ZOOM_EASING = Easing.bezier(0.25, 1, 0.5, 1);

interface AnimatedVideoSegmentProps {
  src: string;
  segment: TimelineSegmentProp;
  startFrom: number;
  endAt: number;
  durationFrames: number;
  muted: boolean;
  globalZoom: number;
  objectPosition: string;
  videoFilter: string;
}

/**
 * Renders a single timeline video segment with optional per-segment
 * Snap Zoom (bezier 0.25, 1, 0.5, 1) or Slow Push-in (continuous 1.0 -> 1.05).
 */
export const AnimatedVideoSegment: React.FC<AnimatedVideoSegmentProps> = ({
  src,
  segment,
  startFrom,
  endAt,
  durationFrames,
  muted,
  globalZoom,
  objectPosition,
  videoFilter,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const motion = segment.cameraMotion || "none";
  const baseZoom = Math.max(1, segment.zoom || 1);
  const zoomFrom = Math.max(1, segment.zoomFrom ?? baseZoom);
  const zoomTo = Math.max(1, segment.zoomTo ?? baseZoom);

  let dynamicScale = baseZoom;

  if (motion === "snap_zoom") {
    const snapFrames = Math.min(
      Math.max(4, Math.round(fps * 0.2)),
      Math.max(1, Math.floor(durationFrames * 0.4))
    );
    dynamicScale = interpolate(frame, [0, snapFrames], [zoomFrom, zoomTo], {
      easing: SNAP_ZOOM_EASING,
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
    });
  } else if (motion === "slow_push_in") {
    const pushTarget = zoomTo > zoomFrom ? zoomTo : zoomFrom * 1.05;
    dynamicScale = interpolate(
      frame,
      [0, Math.max(1, durationFrames - 1)],
      [zoomFrom, pushTarget],
      {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      }
    );
  }

  const totalZoom = Math.max(1, dynamicScale * Math.max(1, globalZoom || 1));

  return (
    <AbsoluteFill style={{ overflow: "hidden" }}>
      <OffthreadVideo
        src={src}
        startFrom={startFrom}
        endAt={endAt}
        muted={muted}
        pauseWhenBuffering
        onError={() => undefined}
        style={{
          width: "100%",
          height: "100%",
          objectFit: "cover",
          objectPosition,
          filter: videoFilter,
          transform: `scale(${totalZoom.toFixed(4)})`,
          transformOrigin: "center center",
        }}
      />
    </AbsoluteFill>
  );
};

interface CameraMotionLayerProps {
  cues: CameraCueProp[];
  children: React.ReactNode;
}

/**
 * Applies timeline-level CameraEffectCues (Snap Zoom & Slow Push-in) over
 * the base video track without needing to split audio/video segments.
 */
export const CameraMotionLayer: React.FC<CameraMotionLayerProps> = ({
  cues,
  children,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  let multiplier = 1.0;

  for (const cue of cues) {
    const startFrame = Math.max(0, Math.round(cue.startSec * fps));
    const endFrame = Math.max(startFrame + 2, Math.round(cue.endSec * fps));
    if (frame < startFrame || frame > endFrame) {
      continue;
    }

    const dur = endFrame - startFrame;
    const localFrame = frame - startFrame;

    if (cue.kind === "snap_zoom") {
      const target = Math.max(1.02, cue.targetScale || 1.15);
      const snapFrames = Math.min(
        Math.max(4, Math.round(fps * 0.2)),
        Math.max(2, Math.floor(dur / 3))
      );

      let cueScale = target;
      if (localFrame < snapFrames) {
        cueScale = interpolate(localFrame, [0, snapFrames], [1.0, target], {
          easing: SNAP_ZOOM_EASING,
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
        });
      } else if (localFrame > dur - snapFrames) {
        cueScale = interpolate(
          localFrame,
          [dur - snapFrames, dur],
          [target, 1.0],
          {
            easing: SNAP_ZOOM_EASING,
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
          }
        );
      }
      multiplier *= cueScale;
    } else if (cue.kind === "slow_push_in") {
      const target = Math.max(1.02, cue.targetScale || 1.05);
      const releaseFrames = Math.min(
        Math.max(4, Math.round(fps * 0.2)),
        Math.max(2, Math.floor(dur * 0.12))
      );
      const peakFrame = Math.max(1, dur - releaseFrames);

      let cueScale: number;
      if (localFrame <= peakFrame) {
        cueScale = interpolate(localFrame, [0, peakFrame], [1.0, target], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
        });
      } else {
        cueScale = interpolate(localFrame, [peakFrame, dur], [target, 1.0], {
          easing: SNAP_ZOOM_EASING,
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
        });
      }
      multiplier *= cueScale;
    }
  }

  return (
    <AbsoluteFill
      style={{
        overflow: "hidden",
        transform:
          Math.abs(multiplier - 1.0) > 0.0005
            ? `scale(${multiplier.toFixed(4)})`
            : undefined,
        transformOrigin: "center center",
      }}
    >
      {children}
    </AbsoluteFill>
  );
};
