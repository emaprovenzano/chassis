import "./ViewerHead.scss";
import type { ComponentProps } from "react";

/** The row above a viewer's content: the path on the left, the view switch or actions on the right. */
export default function ViewerHead({
  className,
  ...rest
}: ComponentProps<"div">) {
  return (
    <div
      className={["viewer-head", className].filter(Boolean).join(" ")}
      {...rest}
    />
  );
}
