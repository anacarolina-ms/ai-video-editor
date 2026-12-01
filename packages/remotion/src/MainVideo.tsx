import React, { useEffect, useState } from "react";
import {
  AbsoluteFill,
  Audio,
  Sequence,
  continueRender,
  delayRender,
  interpolate,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { AnimatedCaptions } from "./components/AnimatedCaptions";
import { AnimatedVideoSegment, CameraMotionLayer } from "./components/CameraMotion";
import { FloatingOverlay } from "./components/FloatingOverlay";
import {
  FramedVideoCard,
  resolveActiveFramedCard,
} from "./components/FramedVideoCard";
import { ImpactWords } from "./components/ImpactWords";
import { MediaGridOverlay } from "./components/MediaGridOverlay";
import { MotionAssets } from "./components/MotionAssets";
import { RetroWindows } from "./components/RetroWindow";
import { RpgIntro } from "./components/RpgIntro";
import { TerminalIntro } from "./components/TerminalIntro";
import { Watermark } from "./components/Watermark";
import { MainVideoProps } from "./types";

const COLOR_GRADE_FILTERS: Record<string, string> = {
  none: "none",
  clean_lofi: "contrast(0.95) brightness(1.03) saturate(0.94) sepia(0.06)",
  warm_film: "contrast(1.04) brightness(1.02) saturate(1.12) sepia(0.14)",
  cool_editorial: "contrast(1.06) brightness(1.01) saturate(0.9) hue-rotate(-6deg)",
  vibrant_pop: "contrast(1.08) brightness(1.03) saturate(1.24)",
  moody_contrast: "contrast(1.18) brightness(0.94) saturate(0.86)",
  bw_editorial: "grayscale(1) contrast(1.16) brightness(1.02)",
};

export const MainVideo: React.FC<MainVideoProps> = (props) => {
  const frame = useCurrentFrame();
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

  const videoFilter = COLOR_GRADE_FILTERS[props.colorPreset] ?? "none";

  const introFrames = props.introCard.enabled
    ? Math.max(1, Math.round(props.introCard.durationSec * fps))
    : 0;
  const introTypingStart = Math.round(fps * 0.25);
  const introTypingDur = Math.max(
    1,
    Math.round(introFrames * 0.62) - introTypingStart
  );
  const watermarkStartFrame = props.introCard.enabled
    ? Math.min(durationInFrames - 1, introFrames + Math.round(fps * 0.15))
    : Math.round(fps * 0.3);
  const watermarkDurationFrames = Math.round(3.2 * fps);

  const activeFramedCard = resolveActiveFramedCard(
    props.framedCard,
    props.framedCardOverrides,
    frame / fps
  );
  const framedCardEnabled = Boolean(activeFramedCard.enabled);
  const hasBottomTagline = Boolean(
    framedCardEnabled && activeFramedCard.bottomTagline.trim()
  );
  const hasAnyFramedCard =
    Boolean(props.framedCard?.enabled) ||
    Boolean(props.framedCardOverrides && props.framedCardOverrides.length > 0);

  const videoTrack = (
    <>
      {/* 1. Base video segments with dynamic camera motion (Snap Zoom & Slow Push-in) */}
      <CameraMotionLayer cues={props.cameraCues || []}>
        {props.sourceVideoUrl &&
          props.segments.map((seg, idx) => {
            const from = Math.max(0, Math.round(seg.timelineStart * fps));
            const nextSeg = props.segments[idx + 1];
            const nextFrom = nextSeg
              ? Math.max(from + 1, Math.round(nextSeg.timelineStart * fps))
              : Math.max(from + 1, Math.round((seg.timelineStart + seg.duration) * fps));
            const segFrames = Math.max(1, nextFrom - from);
            const startFrom = Math.max(0, Math.round(seg.sourceStart * fps));
            const endAt = Math.max(startFrom + 1, Math.round(seg.sourceEnd * fps));

            return (
              <Sequence
                key={`seg-${idx}-${from}`}
                from={from}
                durationInFrames={segFrames}
                premountFor={Math.min(8, Math.max(2, Math.round(fps * 0.25)))}
              >
                <AnimatedVideoSegment
                  src={props.sourceVideoUrl}
                  segment={seg}
                  startFrom={startFrom}
                  endAt={endAt}
                  durationFrames={segFrames}
                  muted={Boolean(props.polishedAudioUrl)}
                  globalZoom={props.globalZoom}
                  objectPosition={objectPosition}
                  videoFilter={videoFilter}
                />
              </Sequence>
            );
          })}
      </CameraMotionLayer>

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
    </>
  );

  return (
    <AbsoluteFill style={{ backgroundColor: "#000000", overflow: "hidden" }}>
      {hasAnyFramedCard ? (
        <FramedVideoCard
          config={activeFramedCard}
          fontWeights={props.fontWeights}
        >
          {videoTrack}
        </FramedVideoCard>
      ) : (
        videoTrack
      )}

      {/* 3. Visual cues (Floating PiP, memes, B-roll, overlays with spring pop) */}
      {props.visualCues.map((cue, idx) => {
        const from = Math.max(0, Math.round(cue.startSec * fps));
        const dur = Math.max(1, Math.round((cue.endSec - cue.startSec) * fps));
        return (
          <Sequence key={`vcue-${idx}-${from}`} from={from} durationInFrames={dur}>
            <FloatingOverlay
              cue={cue}
              durationFrames={dur}
              framedCard={activeFramedCard}
              reserveCaptionAboveVideo={
                Boolean(props.subtitles?.enabled) &&
                props.subtitles?.style === "above_video_centered"
              }
            />
          </Sequence>
        );
      })}

      {/* 3b. Centered media grids (3x1, 1x3, 2x2, 3x3, etc.) */}
      {(props.mediaGrids || []).map((grid, idx) => {
        const from = Math.max(0, Math.round(grid.startSec * fps));
        const dur = Math.max(1, Math.round((grid.endSec - grid.startSec) * fps));
        return (
          <Sequence key={`mgrid-${idx}-${from}`} from={from} durationInFrames={dur}>
            <MediaGridOverlay
              grid={grid}
              durationFrames={dur}
              framedCard={activeFramedCard}
            />
          </Sequence>
        );
      })}

      {/* 4. Audio tracks: polished voice + BGM + SFX + intro typing */}
      {props.polishedAudioUrl && (
        <Audio src={props.polishedAudioUrl} volume={1.0} onError={() => undefined} />
      )}
      {props.bgm && props.bgm.url && (
        <Audio src={props.bgm.url} volume={props.bgm.volume} loop onError={() => undefined} />
      )}
      {props.sfxCues.map((sfx, idx) => {
        const from = Math.max(0, Math.round(sfx.startSec * fps));
        if (from >= durationInFrames) return null;
        const sfxDurFrames = Math.min(
          durationInFrames - from,
          Math.max(Math.round(fps * 0.6), Math.round((sfx.durationSec || 2.5) * fps))
        );
        return (
          <Sequence key={`sfx-${idx}-${from}`} from={from} durationInFrames={sfxDurFrames}>
            <Audio src={sfx.url} volume={sfx.volume} onError={() => undefined} />
          </Sequence>
        );
      })}
      {props.introCard.enabled &&
        props.introCard.typingAudioUrl &&
        (props.introCard.isRealKeyboardAudio ? (
          <Sequence from={introTypingStart} durationInFrames={introTypingDur}>
            <Audio
              src={props.introCard.typingAudioUrl}
              endAt={introTypingDur}
              volume={(f) =>
                interpolate(
                  f,
                  [Math.max(0, introTypingDur - 5), introTypingDur],
                  [0.45, 0],
                  { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
                )
              }
            />
          </Sequence>
        ) : (
          <Sequence from={0} durationInFrames={introFrames}>
            <Audio src={props.introCard.typingAudioUrl} volume={0.65} />
          </Sequence>
        ))}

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
          {props.watermarkAudioUrl && (
            <Audio src={props.watermarkAudioUrl} volume={0.55} />
          )}
        </Sequence>
      )}

      <MotionAssets cues={props.motionCues || []} />
      <RetroWindows
        windows={props.retroWindows || []}
        typingAudioUrl={props.keyboardTypingAudioUrl}
      />
      <ImpactWords overlays={props.textOverlays} fontWeights={props.fontWeights} />
      <AnimatedCaptions
        words={props.words}
        config={props.subtitles}
        overrides={props.subtitleOverrides || []}
        fontWeights={props.fontWeights}
        framedCard={activeFramedCard}
        framedCardActive={
          framedCardEnabled && activeFramedCard.cardAspect !== "bottom_3x4"
        }
        hasBottomTagline={hasBottomTagline}
      />
    </AbsoluteFill>
  );
};
