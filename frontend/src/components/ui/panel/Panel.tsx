import "./Panel.scss";
import type { ComponentProps } from "react";

/** A sidebar panel: fills the sidebar's height; its `PanelList` scrolls. */
export default function Panel({
  className,
  ...rest
}: ComponentProps<"section">) {
  return (
    <section
      className={["panel", className].filter(Boolean).join(" ")}
      {...rest}
    />
  );
}
