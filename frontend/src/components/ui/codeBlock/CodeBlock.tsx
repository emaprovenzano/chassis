import "./CodeBlock.scss";
import type { ComponentProps } from "react";

/** Preformatted text in a scrolling box: a code fence, a tool's output, a JSON input. */
export default function CodeBlock({
  className,
  ...rest
}: ComponentProps<"pre">) {
  return (
    <pre
      className={["code-block", className].filter(Boolean).join(" ")}
      {...rest}
    />
  );
}
