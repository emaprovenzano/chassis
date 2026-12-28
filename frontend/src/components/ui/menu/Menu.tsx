import {
  useEffect,
  useRef,
  type KeyboardEvent,
  type MouseEventHandler,
  type ReactNode,
} from "react";
import AnchoredPanel from "@/components/ui/anchoredPanel/AnchoredPanel";
import type { Anchor } from "@/utils/PlaceMenuUtils";
import "./Menu.scss";

interface MenuProps {
  /** The trigger's box (or a zero-size box at the pointer, for a context menu). */
  anchor: Anchor;
  trigger?: HTMLElement | null;
  label: string;
  /** `body`: the panel clips and one child scrolls (a search field and a footer stay put). */
  scroll?: "panel" | "body";
  /** Focus the first item on open; off when the menu opens with a search field focused. */
  focusFirst?: boolean;
  className?: string;
  onClose: () => void;
  children: ReactNode;
}

/**
 * The one menu: a floating list in a body portal (`AnchoredPanel`, so it never leaves the viewport
 * nor gets clipped), with arrow-key movement between its items. Red is only for items that destroy
 * data (`MenuItem danger`).
 */
export default function Menu({
  anchor,
  trigger,
  label,
  scroll = "panel",
  focusFirst = true,
  className,
  onClose,
  children,
}: MenuProps) {
  const holder = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (focusFirst) {
      holder.current
        ?.querySelector<HTMLElement>('[role^="menuitem"]:not(:disabled)')
        ?.focus();
    }
  }, [focusFirst]);

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") {
      return;
    }
    event.preventDefault();
    const nodes = Array.from(
      event.currentTarget.querySelectorAll<HTMLElement>(
        '[role^="menuitem"]:not(:disabled)'
      )
    );
    if (nodes.length === 0) {
      return;
    }
    const index = nodes.indexOf(document.activeElement as HTMLElement);
    const delta = event.key === "ArrowDown" ? 1 : -1;
    nodes[(index + delta + nodes.length) % nodes.length]?.focus();
  }

  return (
    <AnchoredPanel
      anchor={anchor}
      trigger={trigger}
      className={`menu${className ? ` ${className}` : ""}`}
      ariaLabel={label}
      scroll={scroll}
      onClose={onClose}
      onKeyDown={onKeyDown}
    >
      <div ref={holder} className="menu__holder">
        {children}
      </div>
    </AnchoredPanel>
  );
}

interface MenuItemProps {
  icon?: ReactNode;
  /** A short trailing text (a shortcut, a note). */
  hint?: string;
  /** Something after the label: a count badge. */
  end?: ReactNode;
  danger?: boolean;
  /** A choice among several (renders `menuitemradio`). */
  checked?: boolean;
  /** The place you are in (the open project): marked, still a plain item. */
  current?: boolean;
  disabled?: boolean;
  title?: string;
  onClick: MouseEventHandler<HTMLButtonElement>;
  children: ReactNode;
}

export function MenuItem({
  icon,
  hint,
  end,
  danger,
  checked,
  current,
  disabled,
  title,
  onClick,
  children,
}: MenuItemProps) {
  const classes = [
    "menu__item",
    danger ? "menu__item--danger" : "",
    checked || current ? "is-checked" : "",
  ]
    .filter(Boolean)
    .join(" ");
  return (
    <button
      type="button"
      role={checked === undefined ? "menuitem" : "menuitemradio"}
      aria-checked={checked}
      aria-current={current ? "true" : undefined}
      className={classes}
      disabled={disabled}
      title={title}
      onClick={onClick}
    >
      {icon}
      <span className="menu__label">{children}</span>
      {end}
      {hint && <span className="menu__hint">{hint}</span>}
    </button>
  );
}

export function MenuSeparator() {
  return <div className="menu__sep" role="separator" />;
}
