import "./SectionLabel.scss";
import type { ComponentProps } from "react";

interface SectionLabelProps extends ComponentProps<"div"> {
  /** Inside a list: less indent and a gap above. */
  inList?: boolean;
  /** The "needs you" group: attention colour. */
  need?: boolean;
}

/** The small upper-case heading of a group of rows; a `.section-label__hint` span sits on its right. */
export default function SectionLabel({
  inList = false,
  need = false,
  className,
  ...rest
}: SectionLabelProps) {
  const list = [
    "section-label",
    inList && "section-label--in-list",
    need && "section-label--need",
    className,
  ]
    .filter(Boolean)
    .join(" ");
  return <div className={list} {...rest} />;
}
