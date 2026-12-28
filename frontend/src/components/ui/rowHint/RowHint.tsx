import "./RowHint.scss";
import type { ComponentProps } from "react";

/** The small grey text at the end of a row: a time, a count, a source. */
export default function RowHint({
  className,
  ...rest
}: ComponentProps<"span">) {
  return (
    <span
      className={["row-hint", className].filter(Boolean).join(" ")}
      {...rest}
    />
  );
}
