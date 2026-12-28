import "./Card.scss";
import { useId, type ReactNode } from "react";

interface CardProps {
  /** The block's name; it also names the region for assistive tech. */
  title?: ReactNode;
  /** One quiet line under the title (what it is, or its state: `.card__state.is-ok|is-warn`). */
  hint?: ReactNode;
  /** The block's own action(s), at the end of the header. */
  action?: ReactNode;
  /** `accent` marks a block that needs the user, `danger` a destructive one. */
  tone?: "default" | "accent" | "danger";
  /** The children are rows that run edge to edge (a list, a definition list), not padded content. */
  flush?: boolean;
  className?: string;
  children?: ReactNode;
}

/**
 * A block of a Settings section: a bordered surface with its own title, state and action. One
 * component for every block of every section; a section is a stack of them.
 */
export default function Card({
  title,
  hint,
  action,
  tone = "default",
  flush = false,
  className,
  children,
}: CardProps) {
  const titleId = useId();
  const classes = [
    "card",
    tone !== "default" && `card--${tone}`,
    flush && "card--flush",
    children ? "card--with-body" : "",
    className,
  ]
    .filter(Boolean)
    .join(" ");
  return (
    <section className={classes} aria-labelledby={title ? titleId : undefined}>
      {(title || action) && (
        <header className="card__head">
          <div className="card__text">
            {title && (
              <h3 className="card__title" id={titleId}>
                {title}
              </h3>
            )}
            {hint && <span className="card__hint">{hint}</span>}
          </div>
          {action && <div className="card__action">{action}</div>}
        </header>
      )}
      {children &&
        (flush ? children : <div className="card__body">{children}</div>)}
    </section>
  );
}
