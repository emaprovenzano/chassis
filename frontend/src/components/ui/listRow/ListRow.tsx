import "./ListRow.scss";
import type { ComponentProps } from "react";

interface ListRowOwn {
  selected?: boolean;
  /** Waiting for the user: attention border. */
  attention?: boolean;
  /** The row that was just acted on elsewhere (a search hit): a stronger border. */
  highlighted?: boolean;
}

type ListRowProps =
  | (ListRowOwn & ComponentProps<"div"> & { as?: "div" })
  | (ListRowOwn & ComponentProps<"button"> & { as: "button" });

/**
 * A row of a sidebar list (a session, a memory file). Inside it, `.l1` is the first line and
 * `.l1 .t` its title; further lines are the caller's.
 */
export default function ListRow({
  as = "div",
  selected = false,
  attention = false,
  highlighted = false,
  className,
  ...rest
}: ListRowProps) {
  const list = [
    "list-row",
    selected && "sel",
    attention && "attn",
    highlighted && "hl",
    className,
  ]
    .filter(Boolean)
    .join(" ");
  if (as === "button") {
    return (
      <button
        type="button"
        className={list}
        {...(rest as ComponentProps<"button">)}
      />
    );
  }
  return <div className={list} {...(rest as ComponentProps<"div">)} />;
}
