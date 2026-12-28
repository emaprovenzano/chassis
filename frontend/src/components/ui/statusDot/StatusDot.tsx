import "./StatusDot.scss";
import type { ComponentProps } from "react";

/**
 * A small dot: green when `ok`, red when not, a hollow yellow ring for `warn` (works, needs a look). Decorative (`aria-hidden`) unless the caller gives
 * it `role="img"` and a label.
 */
export default function StatusDot({
  ok,
  warn = false,
  className,
  ...rest
}: { ok: boolean; warn?: boolean } & ComponentProps<"span">) {
  const list = [
    "status-dot",
    warn ? "is-warn" : ok ? "is-ok" : "is-down",
    className,
  ]
    .filter(Boolean)
    .join(" ");
  return (
    <span
      className={list}
      aria-hidden={rest.role ? undefined : true}
      {...rest}
    />
  );
}
