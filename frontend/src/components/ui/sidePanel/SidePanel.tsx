import "./SidePanel.scss";
import { useEffect, useId, useRef, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { X } from "@phosphor-icons/react";
import IconButton from "@/components/ui/iconButton/IconButton";

interface SidePanelProps {
  /** The heading line. */
  title: ReactNode;
  /** Accessible name of the panel; the title when it is text. */
  label?: string;
  /** Buttons or facts next to the title. */
  toolbar?: ReactNode;
  onClose: () => void;
  children: ReactNode;
}

/**
 * The generic side panel beside the chat: a title, a toolbar, a body that scrolls and
 * a close; Esc closes it. On narrow screens the stylesheet turns it into a modal.
 */
export default function SidePanel({
  title,
  label,
  toolbar,
  onClose,
  children,
}: SidePanelProps) {
  const { t } = useTranslation("common");
  const heading = useId();
  const body = useRef<HTMLDivElement>(null);
  useEffect(() => {
    body.current?.focus();
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") {
        event.stopPropagation();
        onClose();
      }
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <aside
      className="side-panel"
      role="dialog"
      aria-labelledby={heading}
      aria-label={label}
    >
      <header className="side-panel__head">
        <h2 id={heading} className="side-panel__title">
          {title}
        </h2>
        {toolbar && <span className="side-panel__tools">{toolbar}</span>}
        <IconButton
          className="side-panel__close"
          onClick={onClose}
          aria-label={t("sidePanel.close")}
          title={t("sidePanel.close")}
        >
          <X className="ic" aria-hidden="true" />
        </IconButton>
      </header>
      <div className="side-panel__body" ref={body} tabIndex={-1}>
        {children}
      </div>
    </aside>
  );
}
