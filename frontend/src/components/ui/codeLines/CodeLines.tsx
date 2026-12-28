import "./CodeLines.scss";
import type { ComponentProps } from "react";

/**
 * A region of code lines. Each line is a `.ln` element whose first span is the line number (the
 * file viewer and the git diff both write their lines that way).
 */
export default function CodeLines({
  className,
  ...rest
}: ComponentProps<"div">) {
  return (
    <div
      className={["code", className].filter(Boolean).join(" ")}
      role="region"
      {...rest}
    />
  );
}
