import React, { useState } from "react";
import { getAssetMediaUrl } from "../api";

export interface AssetThumbProps {
  assetId: string;
  alt: string;
  className?: string;
}

export const AssetThumb: React.FC<AssetThumbProps> = ({
  assetId,
  alt,
  className = "ds-asset-thumb",
}) => {
  const [isVideo, setIsVideo] = useState(false);
  const url = getAssetMediaUrl(assetId);
  if (isVideo) {
    return <video src={url} className={className} muted playsInline preload="metadata" />;
  }
  return (
    <img
      src={url}
      alt={alt}
      loading="lazy"
      className={className}
      onError={() => setIsVideo(true)}
    />
  );
};
