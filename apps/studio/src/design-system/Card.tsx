import React from "react";

export interface CardProps {
  title?: string;
  action?: React.ReactNode;
  as?: "section" | "aside" | "div";
  ariaLabel?: string;
  children: React.ReactNode;
}

export const Card: React.FC<CardProps> = ({
  title,
  action,
  as: Tag = "section",
  ariaLabel,
  children,
}) => (
  <Tag className="ds-card" aria-label={ariaLabel}>
    {(title || action) && (
      <div className="ds-card-header">
        {title && <h2 className="ds-card-title">{title}</h2>}
        {action}
      </div>
    )}
    {children}
  </Tag>
);
