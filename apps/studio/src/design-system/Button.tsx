import React from "react";

export type ButtonVariant = "default" | "primary" | "pink" | "ghost";

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: "md" | "sm";
}

export const Button: React.FC<ButtonProps> = ({
  variant = "default",
  size = "md",
  className = "",
  type = "button",
  ...rest
}) => {
  const variantClass = variant !== "default" ? `ds-btn--${variant}` : "";
  const sizeClass = size === "sm" ? "ds-btn--sm" : "";
  return (
    <button
      type={type}
      className={`ds-btn ${variantClass} ${sizeClass} ${className}`.trim()}
      {...rest}
    />
  );
};
