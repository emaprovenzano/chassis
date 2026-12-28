import { useState, type ReactNode } from "react";
import { CaretRight, Check, X } from "@phosphor-icons/react";
import { useTranslation } from "react-i18next";
import "./TimelineCard.scss";

export type CardResult = "ok" | "fail" | "running";

interface TimelineCardProps {
  icon?: ReactNode;
  name: ReactNode;
  /** The thing the card is about: a path, a command, a pattern. */
  reference?: ReactNode;
  /** Right-aligned detail before the result mark (a count, a duration). */
  meta?: ReactNode;
  /** One mark at the end of the header: ✓ done, ✗ failed, a spinner while it runs. */
  result?: CardResult | null;
  /** Controlled open state; without it the card keeps its own, starting at `defaultOpen`. */
  open?: boolean;
  defaultOpen?: boolean;
  onOpenChange?: (open: boolean) => void;
  /** Body shown when open; without a body the header is not a button. */
  children?: ReactNode;
  /** `pending`: waiting for the user, the border is a little stronger (never a colour). */
  tone?: "neutral" | "pending";
  /** `row`: one line on the thread, no card around it; a failed one is red. */
  variant?: "card" | "row";
  className?: string;
  id?: string;
  tabIndex?: number;
  "aria-label"?: string;
  "data-tool-use-id"?: string;
}

/** The one card of the timeline: a tool call, a plan, a permission request, a checkpoint. */
export default function TimelineCard({
  icon,
  name,
  reference,
  meta,
  result,
  open,
  defaultOpen = false,
  onOpenChange,
  children,
  tone = "neutral",
  variant = "card",
  className,
  id,
  tabIndex,
  "aria-label": ariaLabel,
  "data-tool-use-id": toolUseId,
}: TimelineCardProps) {
  const { t } = useTranslation("common");
  const [own, setOwn] = useState(defaultOpen);
  const isOpen = open ?? own;
  const hasBody =
    children !== undefined && children !== null && children !== false;

  function toggle() {
    const next = !isOpen;
    setOwn(next);
    onOpenChange?.(next);
  }

  const head = (
    <>
      {hasBody && <CaretRight className="ic tcard__chev" aria-hidden="true" />}
      {icon && <span className="tcard__icon">{icon}</span>}
      <span className="tcard__name">{name}</span>
      {reference !== undefined && reference !== null && (
        <span className="tcard__ref">{reference}</span>
      )}
      {meta && <span className="tcard__meta">{meta}</span>}
      {result === "ok" && variant === "card" && (
        <Check
          className="ic tcard__mark tcard__mark--ok"
          weight="bold"
          aria-label={t("timelineCard.ok")}
        />
      )}
      {result === "fail" && (
        <X
          className="ic tcard__mark tcard__mark--fail"
          weight="bold"
          aria-label={t("general.failed")}
        />
      )}
      {result === "running" && (
        <span
          className="tcard__spin"
          role="img"
          aria-label={t("general.running2")}
        />
      )}
    </>
  );

  return (
    <div
      id={id}
      className={`tcard${variant === "row" ? " tcard--row" : ""}${tone === "pending" ? " tcard--pending" : ""}${isOpen ? " is-open" : ""}${className ? ` ${className}` : ""}`}
      data-result={result ?? undefined}
      tabIndex={tabIndex}
      aria-label={ariaLabel}
      data-tool-use-id={toolUseId}
    >
      {hasBody ? (
        <button
          type="button"
          className="tcard__head"
          aria-expanded={isOpen}
          onClick={toggle}
        >
          {head}
        </button>
      ) : (
        <div className="tcard__head">{head}</div>
      )}
      {hasBody && isOpen && <div className="tcard__body">{children}</div>}
    </div>
  );
}
