import "./Disclosure.scss";
import type { ReactNode } from "react";

interface DisclosureProps {
  summary: ReactNode;
  /** Draw a rule above it (inside a card, after other content). */
  ruled?: boolean;
  className?: string;
  children: ReactNode;
}

/** A closed-by-default block for what most people never need; the summary says what is inside. */
export default function Disclosure({
  summary,
  ruled = false,
  className,
  children,
}: DisclosureProps) {
  const classes = ["disclosure", ruled && "disclosure--ruled", className]
    .filter(Boolean)
    .join(" ");
  return (
    <details className={classes}>
      <summary className="disclosure__summary">{summary}</summary>
      <div className="disclosure__body">{children}</div>
    </details>
  );
}
