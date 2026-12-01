import React from "react";

export type BadgeTone = "neutral" | "lime" | "pink" | "olive";

export interface BadgeProps {
  tone?: BadgeTone;
  children: React.ReactNode;
}

export const Badge: React.FC<BadgeProps> = ({ tone = "neutral", children }) => {
  const toneClass = tone !== "neutral" ? `ds-badge--${tone}` : "";
  return <span className={`ds-badge ${toneClass}`.trim()}>{children}</span>;
};
