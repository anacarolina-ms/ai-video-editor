import React, { useEffect, useRef, useState } from "react";
import { Player, type PlayerRef } from "@remotion/player";
import { MainVideo } from "@remotion-src/MainVideo";
import type { MainVideoProps } from "@remotion-src/types";
import { Badge, Button, Card } from "../design-system";

export interface PlayerStageProps {
  remotionProps: MainVideoProps | null;
  fallbackDurationSec: number;
  renderKey: string;
  summaryPt?: string;
  playerRef?: React.RefObject<PlayerRef | null>;
  onTimeChange?: (timeSec: number) => void;
  visualCues?: Array<Record<string, unknown>>;
  currentTimeSec?: number;
  selectedVisualIndex?: number | null;
  onTransformVisualCue?: (
    index: number,
    patch: { x: number; y: number; scale_ratio: number }
  ) => void;
}

function defaultPosForPreset(position: string): { x: number; y: number } {
  switch (position) {
    case "above_video":
      return { x: 0.5, y: 0.22 };
    case "below_video":
      return { x: 0.5, y: 0.84 };
    case "top":
      return { x: 0.5, y: 0.18 };
    case "bottom":
      return { x: 0.5, y: 0.78 };
    case "pip_top_left":
      return { x: 0.24, y: 0.2 };
    case "pip_top_right":
      return { x: 0.76, y: 0.2 };
    case "pip_bottom_left":
      return { x: 0.24, y: 0.72 };
    case "pip_bottom_right":
      return { x: 0.76, y: 0.72 };
    case "side_left_upper":
      return { x: 0.22, y: 0.3 };
    case "side_right_upper":
      return { x: 0.78, y: 0.3 };
    case "side_left_lower":
      return { x: 0.22, y: 0.68 };
    case "side_right_lower":
      return { x: 0.78, y: 0.68 };
    default:
      return { x: 0.5, y: 0.36 };
  }
}

export const PlayerStage: React.FC<PlayerStageProps> = ({
  remotionProps,
  fallbackDurationSec,
  renderKey,
  summaryPt,
  playerRef,
  onTimeChange,
  visualCues = [],
  currentTimeSec = 0,
  selectedVisualIndex = null,
  onTransformVisualCue,
}) => {
  const [retryCount, setRetryCount] = useState(0);
  const stageBoxRef = useRef<HTMLDivElement | null>(null);
  const fps = remotionProps?.fps || 30;
  const durationInFrames = Math.max(
    1,
    remotionProps?.durationInFrames || Math.round((fallbackDurationSec || 1) * fps)
  );
  const compWidth = remotionProps?.width || 1080;
  const compHeight = remotionProps?.height || 1920;

  useEffect(() => {
    const player = playerRef?.current;
    if (!player || !onTimeChange) return;
    const handleFrameUpdate = (e: { detail: { frame: number } }) => {
      onTimeChange(e.detail.frame / fps);
    };
    player.addEventListener("frameupdate", handleFrameUpdate);
    return () => {
      player.removeEventListener("frameupdate", handleFrameUpdate);
    };
  }, [playerRef, onTimeChange, fps, renderKey, retryCount]);

  const activeVisuals = visualCues
    .map((cue, index) => ({ cue, index }))
    .filter(({ cue }) => {
      if (cue.position === "fullscreen") return false;
      const start = Number(cue.start ?? 0);
      const end = Number(cue.end ?? start + 2);
      return currentTimeSec >= start && currentTimeSec <= end;
    });

  const startStageTransform = (
    e: React.PointerEvent,
    index: number,
    cue: Record<string, unknown>,
    mode: "move" | "resize"
  ) => {
    if (!onTransformVisualCue || !stageBoxRef.current) return;
    e.stopPropagation();
    e.preventDefault();
    const rect = stageBoxRef.current.getBoundingClientRect();
    const presetPos = defaultPosForPreset(String(cue.position || "center"));
    const origX = typeof cue.x === "number" ? cue.x : presetPos.x;
    const origY = typeof cue.y === "number" ? cue.y : presetPos.y;
    const origScale = Number(cue.scale_ratio ?? 0.45);
    const startClientX = e.clientX;
    const startClientY = e.clientY;

    const onMove = (ev: PointerEvent) => {
      const dx = (ev.clientX - startClientX) / Math.max(1, rect.width);
      const dy = (ev.clientY - startClientY) / Math.max(1, rect.height);
      if (mode === "move") {
        const nextX = Number(Math.max(0.06, Math.min(0.94, origX + dx)).toFixed(3));
        const nextY = Number(Math.max(0.06, Math.min(0.94, origY + dy)).toFixed(3));
        onTransformVisualCue(index, { x: nextX, y: nextY, scale_ratio: origScale });
      } else {
        const nextScale = Number(Math.max(0.15, Math.min(1.0, origScale + dx * 1.6)).toFixed(3));
        onTransformVisualCue(index, { x: origX, y: origY, scale_ratio: nextScale });
      }
    };

    const onUp = () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
    };

    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
  };

  return (
    <Card
      title="Preview ao vivo"
      ariaLabel="Pré-visualização do vídeo em tempo real"
      action={
        <Badge tone="olive">
          {compWidth}×{compHeight} • {fps}fps
        </Badge>
      }
    >
      <div className="ds-player-stage">
        {remotionProps ? (
          <div
            ref={stageBoxRef}
            style={{
              position: "relative",
              width: compHeight > compWidth ? "min(360px, 100%)" : "100%",
              maxHeight: "68dvh",
              aspectRatio: `${compWidth} / ${compHeight}`,
            }}
          >
            <Player
              ref={playerRef}
              key={`${renderKey}-r${retryCount}`}
              component={MainVideo}
              inputProps={remotionProps}
              durationInFrames={durationInFrames}
              compositionWidth={compWidth}
              compositionHeight={compHeight}
              fps={fps}
              controls
              errorFallback={({ error }: { error: Error }) => (
                <div
                  style={{
                    padding: "20px",
                    color: "#f6f7f3",
                    textAlign: "center",
                    display: "flex",
                    flexDirection: "column",
                    alignItems: "center",
                    gap: "12px",
                    maxWidth: "340px",
                  }}
                >
                  <strong style={{ color: "#E89EB8" }}>Erro no Preview</strong>
                  <code style={{ fontSize: "12px", wordBreak: "break-word", opacity: 0.9 }}>
                    {error.message}
                  </code>
                  <Button size="sm" variant="primary" onClick={() => setRetryCount((c) => c + 1)}>
                    Recarregar Player
                  </Button>
                </div>
              )}
              style={{
                width: "100%",
                height: "100%",
                borderRadius: "10px",
                overflow: "hidden",
              }}
            />

            {onTransformVisualCue && activeVisuals.length > 0 && (
              <div className="ds-preview-overlay-layer">
                {activeVisuals.map(({ cue, index }) => {
                  const presetPos = defaultPosForPreset(String(cue.position || "center"));
                  const x = typeof cue.x === "number" ? cue.x : presetPos.x;
                  const y = typeof cue.y === "number" ? cue.y : presetPos.y;
                  const scale = Number(cue.scale_ratio ?? 0.45);
                  const isSel = selectedVisualIndex === index;
                  return (
                    <div
                      key={`stage-vis-${index}`}
                      className={`ds-preview-box ${isSel ? "ds-preview-box--selected" : ""}`.trim()}
                      style={{
                        left: `${x * 100}%`,
                        top: `${y * 100}%`,
                        width: `${Math.max(16, Math.min(92, scale * 100))}%`,
                        height: `${Math.max(12, Math.min(55, scale * 46))}%`,
                      }}
                      onPointerDown={(e) => startStageTransform(e, index, cue, "move")}
                      title="Arraste para mover ou use o ponto verde no canto para redimensionar"
                    >
                      <span className="ds-preview-box-tag">
                        {Math.round(scale * 100)}%
                      </span>
                      <span
                        className="ds-preview-resize-handle"
                        onPointerDown={(e) => startStageTransform(e, index, cue, "resize")}
                        title="Redimensionar"
                      />
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        ) : (
          <p className="ds-muted" style={{ color: "#c5c9bc", textAlign: "center", padding: "24px" }}>
            Envie um vídeo pelo Telegram ou selecione um projeto acima para carregar o player.
          </p>
        )}
      </div>

      {summaryPt && (
        <p className="ds-muted">
          <strong style={{ color: "var(--text-primary)" }}>Resumo:</strong> {summaryPt}
        </p>
      )}
    </Card>
  );
};
