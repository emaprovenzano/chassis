import "./IconButton.scss";
import type { ComponentProps } from "react";

interface IconButtonProps extends ComponentProps<"button"> {
  /** A toggle that is switched on. */
  on?: boolean;
}

/** A square button holding only an icon; give it `aria-label` and `title`. */
export default function IconButton({
  on = false,
  className,
  type = "button",
  ...rest
}: IconButtonProps) {
  const list = ["icon-button", on && "icon-button--on", className]
    .filter(Boolean)
    .join(" ");
  return <button type={type} className={list} {...rest} />;
}
