import "./PanelList.scss";
import type { ComponentProps } from "react";

/** The scrolling list of a sidebar panel. */
export default function PanelList({
  className,
  ...rest
}: ComponentProps<"div">) {
  return (
    <div
      className={["panel-list", className].filter(Boolean).join(" ")}
      {...rest}
    />
  );
}
