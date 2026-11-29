import React from "react";
import { Composition } from "remotion";
import { MainVideo } from "./MainVideo";
import { DEFAULT_MAIN_VIDEO_PROPS, MainVideoProps } from "./types";

export const RemotionRoot: React.FC = () => {
  return (
    <Composition
      id="MainVideo"
      component={MainVideo}
      durationInFrames={DEFAULT_MAIN_VIDEO_PROPS.durationInFrames}
      fps={DEFAULT_MAIN_VIDEO_PROPS.fps}
      width={DEFAULT_MAIN_VIDEO_PROPS.width}
      height={DEFAULT_MAIN_VIDEO_PROPS.height}
      defaultProps={DEFAULT_MAIN_VIDEO_PROPS}
      calculateMetadata={({ props }) => {
        const typedProps = props as unknown as MainVideoProps;
        return {
          width: Math.max(16, Math.round(typedProps.width || 1920)),
          height: Math.max(16, Math.round(typedProps.height || 1080)),
          fps: Math.max(1, Math.round(typedProps.fps || 30)),
          durationInFrames: Math.max(
            1,
            Math.round(typedProps.durationInFrames || 90)
          ),
        };
      }}
    />
  );
};
