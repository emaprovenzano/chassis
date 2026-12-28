import type { CSSProperties, MouseEventHandler, ReactNode } from "react";
import "./Badge.scss";

export type BadgeVariant =
  | "neutral"
  | "accent"
  | "attention"
  | "info"
  | "danger"
  | "success"
  | "model"
  | "count";

interface BadgeProps {
  variant?: BadgeVariant;
  /** A leading status dot; `pulse` animates it (running, your turn). */
  dot?: "attention" | "info" | "danger";
  pulse?: boolean;
  /** The colour of a connection or a project: carried by the badge itself, never a second dot. */
  color?: string | null;
  mono?: boolean;
  title?: string;
  className?: string;
  children: ReactNode;
  /** A toggle (filter chip): renders a button that reports `pressed`. */
  onClick?: MouseEventHandler<HTMLButtonElement>;
  pressed?: boolean;
  "aria-label"?: string;
}

/** The one badge: status, count, model, connection, scope, filter. A look is a variant, not a new class. */
export default function Badge({
  variant = "neutral",
  dot,
  pulse = false,
  color,
  mono = false,
  title,
  className,
  children,
  onClick,
  pressed,
  "aria-label": ariaLabel,
}: BadgeProps) {
  const classes = [
    "badge",
    `badge--${variant}`,
    mono ? "badge--mono" : "",
    color ? "badge--colored" : "",
    onClick ? "badge--btn" : "",
    className ?? "",
  ]
    .filter(Boolean)
    .join(" ");
  const style = color ? ({ "--c": color } as CSSProperties) : undefined;
  const body = (
    <>
      {dot && (
        <span
          className={`badge__dot badge__dot--${dot}${pulse ? " is-pulse" : ""}`}
          aria-hidden="true"
        />
      )}
      {children}
    </>
  );
  if (onClick) {
    return (
      <button
        type="button"
        className={classes}
        style={style}
        title={title}
        aria-label={ariaLabel}
        aria-pressed={pressed}
        onClick={onClick}
      >
        {body}
      </button>
    );
  }
  return (
    <span
      className={classes}
      style={style}
      title={title}
      aria-label={ariaLabel}
    >
      {body}
    </span>
  );
}
