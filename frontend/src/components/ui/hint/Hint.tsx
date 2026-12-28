import "./Hint.scss";
import type { ComponentProps } from "react";

/** A line of quiet explanation under a form row or a step. */
export default function Hint({ className, ...rest }: ComponentProps<"p">) {
  return (
    <p className={["hint", className].filter(Boolean).join(" ")} {...rest} />
  );
}
