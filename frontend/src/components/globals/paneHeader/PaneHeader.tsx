import "./PaneHeader.scss";
import type { ComponentProps } from "react";

/** The bar above a pane: an `h1` that takes the room, then badges and actions. */
export default function PaneHeader({
  className,
  ...rest
}: ComponentProps<"header">) {
  return (
    <header
      className={["pane-header", className].filter(Boolean).join(" ")}
      {...rest}
    />
  );
}
