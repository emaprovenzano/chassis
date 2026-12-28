import "./Terminal.scss";
import type { ComponentProps } from "react";

/** Command output on the terminal background. Wrap the prompt character in `.terminal__dim`. */
export default function Terminal({
  className,
  ...rest
}: ComponentProps<"div">) {
  return (
    <div
      className={["terminal", className].filter(Boolean).join(" ")}
      {...rest}
    />
  );
}
