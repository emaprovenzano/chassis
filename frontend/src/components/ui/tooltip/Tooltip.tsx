import {
  cloneElement,
  useId,
  useState,
  type ReactElement,
  type ReactNode,
} from "react";
import "./Tooltip.scss";

interface TooltipProps {
  /** What the tooltip says: a short label, or several lines. */
  content: ReactNode;
  /** The control it describes: one focusable element, which gets `aria-describedby`. */
  children: ReactElement<{ "aria-describedby"?: string }>;
  /** Which edge of the control the bubble lines up with; `end` for a control at the right edge. */
  align?: "center" | "start" | "end";
  /** Above the control by default; below it at the top of the screen; beside it for a rail. */
  side?: "top" | "bottom" | "left" | "right";
}

/**
 * A tooltip for icon-only and read-only controls: shown on hover and on keyboard focus, closed by a click, never on
 * touch. It is plain CSS (no measuring), so it stays cheap; place it with `align` and `side` where
 * it would clip.
 */
export default function Tooltip({
  content,
  children,
  align = "center",
  side = "top",
}: TooltipProps) {
  const id = useId();
  // a press closes the bubble until the pointer leaves the control
  const [pressed, setPressed] = useState(false);
  return (
    <span
      className="tip-wrap"
      data-pressed={pressed || undefined}
      onPointerDown={() => setPressed(true)}
      onPointerLeave={() => setPressed(false)}
    >
      {cloneElement(children, { "aria-describedby": id })}
      <span
        id={id}
        role="tooltip"
        className={`tip tip--${side}${side === "top" || side === "bottom" ? ` tip--${align}` : ""}`}
      >
        {content}
      </span>
    </span>
  );
}
