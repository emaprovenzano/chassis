import "./BodyBlock.scss";
import type { ComponentProps } from "react";

/** A block under a card's header, with its own top rule: diffs, terminals, nested calls. */
export default function BodyBlock({
  className,
  ...rest
}: ComponentProps<"div">) {
  return (
    <div
      className={["body-block", className].filter(Boolean).join(" ")}
      {...rest}
    />
  );
}
