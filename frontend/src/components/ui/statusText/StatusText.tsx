import "./StatusText.scss";
import type { ComponentProps } from "react";

type StatusTextProps = (ComponentProps<"p"> | ComponentProps<"span">) & {
  /** `panel-error`: under a panel's title; `form-error` and `form-ok`: in a form or a modal footer. */
  variant: "panel-error" | "form-error" | "form-ok";
  as?: "p" | "span";
};

/** A one-line status: an error in the danger colour or a quiet "saved". Errors that follow an action take `role="alert"`. */
export default function StatusText({
  variant,
  as = "p",
  className,
  ...rest
}: StatusTextProps) {
  const list = ["status-text", `status-text--${variant}`, className]
    .filter(Boolean)
    .join(" ");
  return as === "span" ? (
    <span className={list} {...(rest as ComponentProps<"span">)} />
  ) : (
    <p className={list} {...(rest as ComponentProps<"p">)} />
  );
}
