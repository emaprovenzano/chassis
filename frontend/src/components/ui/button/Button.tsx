import "./Button.scss";
import type { ComponentProps } from "react";

export type ButtonVariant =
  "secondary" | "primary" | "danger" | "ghost" | "link";
export type ButtonSize = "md" | "sm" | "tool";

interface ButtonProps extends ComponentProps<"button"> {
  /** `primary` is the one filled button of a view; `link` is text only, no box. */
  variant?: ButtonVariant;
  size?: ButtonSize;
  /** Fills the free width of a flex row. */
  grow?: boolean;
  /** A toggle that is switched on. */
  on?: boolean;
}

/** The one text button. Every visual difference is a variant, never a copy of the rules. */
export default function Button({
  variant = "secondary",
  size = "md",
  grow = false,
  on = false,
  className,
  type = "button",
  ...rest
}: ButtonProps) {
  const classes =
    variant === "link"
      ? ["button-link"]
      : [
          "button",
          variant !== "secondary" && `button--${variant}`,
          size !== "md" && `button--${size}`,
          grow && "button--grow",
          on && "button--on",
        ];
  const list = [...classes, className].filter(Boolean).join(" ");
  return <button type={type} className={list} {...rest} />;
}
