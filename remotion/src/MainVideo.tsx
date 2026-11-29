import React, { useEffect, useState } from "react";
import {
  AbsoluteFill,
  Audio,
  Img,
  OffthreadVideo,
  Sequence,
  continueRender,
  delayRender,
  useVideoConfig,
} from "remotion";
import { AnimatedCaptions } from "./components/AnimatedCaptions";
import { ImpactWords } from "./components/ImpactWords";
import { MotionAssets } from "./components/MotionAssets";
import { RpgIntro } from "./components/RpgIntro";
import { TerminalIntro } from "./components/TerminalIntro";
import { Watermark } from "./components/Watermark";
import { MainVideoProps, VisualCueProp } from "./types";

const VisualCueLayer: React.FC<{ cue: VisualCueProp }> = ({ cue }) => {
  const { width, height } = useVideoConfig();

  const mediaStyle: React.CSSProperties = {
    width: "100%",
    height: "100%",
    objectFit: cue.mode === "fullscreen" ? "cover" : "contain",
  };

  let containerStyle: React.CSSProperties = {
    position: "absolute",
    inset: 0,
    display: "flex",
    alignItems: "center",
    justifyContent: "center",
    pointerEvents: "none",
  };

  if (cue.mode === "pip_top_right") {
    const boxW = Math.round(width * Math.min(0.42, Math.max(0.18, cue.scale || 0.28)));
    containerStyle = {
      position: "absolute",
      top: 48,
      right: 48,
      width: boxW,
      height: Math.round(boxW * 0.75),
      borderRadius: 16,
      overflow: "hidden",
      boxShadow: "0 16px 40px rgba(0,0,0,0.4)",
      pointerEvents: "none",
    };
  } else if (cue.mode === "pip_top_left") {
    const boxW = Math.round(width * Math.min(0.42, Math.max(0.18, cue.scale || 0.28)));
    containerStyle = {
      position: "absolute",
      top: 48,
      left: 48,
      width: boxW,
      height: Math.round(boxW * 0.75),
      borderRadius: 16,
      overflow: "hidden",
      boxShadow: "0 16px 40px rgba(0,0,0,0.4)",
      pointerEvents: "none",
    };
  } else if (cue.mode === "center_overlay") {
    const boxW = Math.round(width * Math.min(0.65, Math.max(0.2, cue.scale || 0.35)));
    containerStyle = {
      position: "absolute",
      left: Math.round((width - boxW) / 2),
      top: Math.round(height * 0.16),
      width: boxW,
      height: Math.round(height * 0.38),
      display: "flex",
      alignItems: "center",
      justifyContent: "center",
      pointerEvents: "none",
    };
  }

  return (
    <div style={containerStyle}>
      {cue.kind === "video" ? (
        <OffthreadVideo src={cue.url} muted style={mediaStyle} />
      ) : (
        <Img src={cue.url} style={mediaStyle} />
      )}
    </div>
  );
};

export const MainVideo: React.FC<MainVideoProps> = (props) => {
  const { fps, durationInFrames } = useVideoConfig();
  const [fontHandle] = useState(() =>
    props.fonts.length > 0 ? delayRender("Loading brand fonts") : null
  );

  useEffect(() => {
    if (fontHandle === null) return;
    let cancelled = false;

    const loadAllFonts = async () => {
      try {
        await Promise.all(
          props.fonts.map(async (f) => {
            try {
              const face = new FontFace(f.family, `url(${f.url})`, {
                weight: f.weight || "400",
                style: f.style || "normal",
              });
              const loaded = await face.load();
              document.fonts.add(loaded);
            } catch {
              // Ignore individual missing/corrupt font files so render never stalls
            }
          })
        );
      } finally {
        if (!cancelled) {
          continueRender(fontHandle);
        }
      }
    };

    void loadAllFonts();
    return () => {
      cancelled = true;
    };
  }, [fontHandle, props.fonts]);

  const objectPosition =
    props.cropMode === "left"
      ? "left center"
      : props.cropMode === "right"
        ? "right center"
        : "center center";

  const videoFilter =
    props.colorPreset === "clean_lofi"
      ? "contrast(0.95) brightness(1.03) saturate(0.94) sepia(0.06)"
      : "none";

  const introFrames = props.introCard.enabled
    ? Math.max(1, Math.round(props.introCard.durationSec * fps))
    : 0;
  const watermarkStartFrame = props.introCard.enabled
    ? Math.min(durationInFrames - 1, introFrames + Math.round(fps * 0.15))
    : Math.round(fps * 0.3);
  const watermarkDurationFrames = Math.round(3.2 * fps);

  return (
    <AbsoluteFill style={{ backgroundColor: "#000000", overflow: "hidden" }}>
      {/* 1. Base video segments */}
      {props.sourceVideoUrl &&
        props.segments.map((seg, idx) => {
          const from = Math.max(0, Math.round(seg.timelineStart * fps));
          const segFrames = Math.max(1, Math.round(seg.duration * fps));
          const startFrom = Math.max(0, Math.round(seg.sourceStart * fps));
          const endAt = Math.max(startFrom + 1, Math.round(seg.sourceEnd * fps));
          const totalZoom = Math.max(1, (seg.zoom || 1) * (props.globalZoom || 1));

          return (
            <Sequence
              key={`seg-${idx}-${from}`}
              from={from}
              durationInFrames={segFrames}
            >
              <AbsoluteFill style={{ overflow: "hidden" }}>
                <OffthreadVideo
                  src={props.sourceVideoUrl}
                  startFrom={startFrom}
                  endAt={endAt}
                  muted={Boolean(props.polishedAudioUrl)}
                  style={{
                    width: "100%",
                    height: "100%",
                    objectFit: "cover",
                    objectPosition,
                    filter: videoFilter,
                    transform: `scale(${totalZoom})`,
                    transformOrigin: "center center",
                  }}
                />
              </AbsoluteFill>
            </Sequence>
          );
        })}

      {/* 2. Optional subtle 35mm analog grain texture */}
      {props.filmGrain35mm && (
        <AbsoluteFill
          style={{
            pointerEvents: "none",
            opacity: 0.06,
            mixBlendMode: "overlay",
            backgroundImage:
              "radial-gradient(rgba(255,255,255,0.6) 1px, transparent 0), radial-gradient(rgba(0,0,0,0.6) 1px, transparent 0)",
            backgroundSize: "4px 4px",
            backgroundPosition: "0 0, 2px 2px",
          }}
        />
      )}

      {/* 3. Visual cues (B-roll, stickers, overlays) */}
      {props.visualCues.map((cue, idx) => {
        const from = Math.max(0, Math.round(cue.startSec * fps));
        const dur = Math.max(1, Math.round((cue.endSec - cue.startSec) * fps));
        return (
          <Sequence key={`vcue-${idx}-${from}`} from={from} durationInFrames={dur}>
            <VisualCueLayer cue={cue} />
          </Sequence>
        );
      })}

      {/* 4. Audio tracks: polished voice + BGM + SFX + intro typing */}
      {props.polishedAudioUrl && <Audio src={props.polishedAudioUrl} volume={1.0} />}
      {props.bgm && props.bgm.url && (
        <Audio src={props.bgm.url} volume={props.bgm.volume} loop />
      )}
      {props.sfxCues.map((sfx, idx) => {
        const from = Math.max(0, Math.round(sfx.startSec * fps));
        return (
          <Sequence key={`sfx-${idx}-${from}`} from={from}>
            <Audio src={sfx.url} volume={sfx.volume} />
          </Sequence>
        );
      })}
      {props.introCard.enabled && props.introCard.typingAudioUrl && (
        <Sequence from={0} durationInFrames={introFrames}>
          <Audio src={props.introCard.typingAudioUrl} volume={0.65} />
        </Sequence>
      )}

      {/* 5. Motion Graphics Overlays */}
      {props.introCard.enabled && (
        <Sequence from={0} durationInFrames={introFrames}>
          {props.introCard.style.startsWith("rpg_") ? (
            <RpgIntro config={props.introCard} />
          ) : (
            <TerminalIntro config={props.introCard} />
          )}
        </Sequence>
      )}

      {props.watermarkText.trim() !== "" && watermarkStartFrame < durationInFrames && (
        <Sequence
          from={watermarkStartFrame}
          durationInFrames={Math.min(
            watermarkDurationFrames,
            durationInFrames - watermarkStartFrame
          )}
        >
          <Watermark
            text={props.watermarkText}
            durationFrames={watermarkDurationFrames}
            fontWeights={props.fontWeights}
          />
        </Sequence>
      )}

      <MotionAssets cues={props.motionCues || []} />
      <ImpactWords overlays={props.textOverlays} fontWeights={props.fontWeights} />
      <AnimatedCaptions
        words={props.words}
        config={props.subtitles}
        fontWeights={props.fontWeights}
      />
    </AbsoluteFill>
  );
};
