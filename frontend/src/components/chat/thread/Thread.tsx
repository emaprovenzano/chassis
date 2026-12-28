import "./Thread.scss";
import type { ComponentProps } from "react";

/** The column of messages and cards of a conversation or a run's event stream. */
export default function Thread({ className, ...rest }: ComponentProps<"div">) {
  return (
    <div
      className={["thread", className].filter(Boolean).join(" ")}
      {...rest}
    />
  );
}
