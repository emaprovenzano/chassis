import type { KeyboardEvent, ReactNode } from "react";
import "./Tabs.scss";

export interface TabItem<T extends string> {
  id: T;
  label: string;
  icon?: ReactNode;
  /** A count or mark after the label (a Badge). */
  badge?: ReactNode;
  title?: string;
}

interface TabsProps<T extends string> {
  items: ReadonlyArray<TabItem<T>>;
  value: T;
  onChange: (id: T) => void;
  /** Accessible name of the tab list. */
  label: string;
  /**
   * `panel`: icon + label with an underline, the label collapses to the icon in a narrow container.
   * `segmented`: a small switch between a few views of the same content.
   */
  variant?: "panel" | "segmented";
  /** Ids for aria: each tab is `${idPrefix}-${id}`, controlling `panelId` when given. */
  idPrefix?: string;
  panelId?: string;
  className?: string;
}

/** Tabs for a panel, the same for the left and the right side; a segmented switch is a variant. */
export default function Tabs<T extends string>({
  items,
  value,
  onChange,
  label,
  variant = "panel",
  idPrefix,
  panelId,
  className,
}: TabsProps<T>) {
  // Arrow keys move the selection, Home and End jump to the ends (the selected tab is the tab stop).
  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    const at = items.findIndex((item) => item.id === value);
    let next = -1;
    if (event.key === "ArrowRight") next = (at + 1) % items.length;
    else if (event.key === "ArrowLeft")
      next = (at - 1 + items.length) % items.length;
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = items.length - 1;
    if (next < 0) return;
    event.preventDefault();
    onChange(items[next].id);
    const tabs =
      event.currentTarget.querySelectorAll<HTMLElement>('[role="tab"]');
    tabs[next]?.focus();
  }

  return (
    <div
      className={`tabs tabs--${variant}${className ? ` ${className}` : ""}`}
      role="tablist"
      aria-label={label}
      onKeyDown={onKeyDown}
    >
      {items.map((item) => (
        <button
          key={item.id}
          type="button"
          role="tab"
          id={idPrefix ? `${idPrefix}-${item.id}` : undefined}
          aria-selected={value === item.id}
          tabIndex={value === item.id ? 0 : -1}
          aria-controls={panelId}
          title={item.title ?? item.label}
          className={`tabs__tab${value === item.id ? " on" : ""}`}
          onClick={() => onChange(item.id)}
        >
          {item.icon}
          <span className="tabs__label">{item.label}</span>
          {item.badge}
        </button>
      ))}
    </div>
  );
}
