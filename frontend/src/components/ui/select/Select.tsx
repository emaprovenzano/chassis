import "./Select.scss";
import {
  Fragment,
  useId,
  useRef,
  useState,
  type KeyboardEvent,
  type ReactNode,
} from "react";
import { CaretDown, Check } from "@phosphor-icons/react";
import AnchoredPanel from "@/components/ui/anchoredPanel/AnchoredPanel";
import type { Anchor } from "@/utils/PlaceMenuUtils";
import "./Select.scss";

export interface SelectOption {
  value: string;
  label: ReactNode;
  /** Listed but not pickable (a model that is not available, a missing folder). */
  disabled?: boolean;
  /** Native tooltip of the item. */
  title?: string;
  /** The group it belongs to, listed under a heading; consecutive options share one group. */
  group?: string;
}

interface SelectProps {
  /** Accessible name of the control: the trigger and the panel. */
  label: string;
  value: string;
  options: SelectOption[];
  onChange: (value: string) => void;
  /** Shown before the label, e.g. a policy shield or an effort sparkle. */
  icon?: ReactNode;
  /** Extra classes for the trigger (layout only: widths, flex). */
  className?: string;
  /** The value is code (a path, a branch name): monospace in the trigger and in the panel. */
  mono?: boolean;
  title?: string;
  disabled?: boolean;
  /** Shown, muted, while no option is selected (an empty value). */
  placeholder?: string;
  /** ``sm`` is a smaller trigger for the lines of small text under a form. */
  size?: "md" | "sm";
}

/**
 * One dropdown for every page: the trigger keeps the `.dd` shell the native selects had,
 * the panel is the project menu's box (`AnchoredPanel`, same radius, shadow, padding and item
 * height), with a check on the selected item. No search field: these lists are short.
 *
 * Keyboard: Enter/Space/ArrowDown/ArrowUp open, arrows and Home/End move, Enter/Space pick, Esc
 * closes and returns the focus to the trigger. The focus never leaves the trigger: the active item
 * is announced with `aria-activedescendant`.
 */
export default function Select({
  label,
  value,
  options,
  onChange,
  icon,
  className,
  mono = false,
  title,
  disabled,
  placeholder,
  size = "md",
}: SelectProps) {
  const id = useId();
  const triggerRef = useRef<HTMLButtonElement>(null);
  /** The same element in state: `AnchoredPanel` asks for it during render, and a ref must not be read there. */
  const [trigger, setTrigger] = useState<HTMLButtonElement | null>(null);
  const [open, setOpen] = useState(false);
  const [anchor, setAnchor] = useState<Anchor | null>(null);
  const [active, setActive] = useState(0);

  const all = options;
  const selected = all.find((option) => option.value === value);

  function openPanel() {
    const element = triggerRef.current;
    const box = element?.getBoundingClientRect();
    if (!element || !box) {
      return;
    }
    setTrigger(element);
    setAnchor({
      left: box.left,
      top: box.top,
      right: box.right,
      bottom: box.bottom,
    });
    const at = all.findIndex((option) => option.value === value);
    setActive(at >= 0 ? at : 0);
    setOpen(true);
  }

  function closePanel(focusTrigger = false) {
    setOpen(false);
    if (focusTrigger) {
      triggerRef.current?.focus();
    }
  }

  function pick(option: SelectOption | undefined) {
    if (!option || option.disabled) {
      return;
    }
    closePanel(true);
    if (option.value !== value) {
      onChange(option.value);
    }
  }

  /** The next enabled item, wrapping and skipping disabled ones. */
  function move(step: 1 | -1) {
    if (all.length === 0) {
      return;
    }
    let next = active;
    for (let i = 0; i < all.length; i += 1) {
      next = (next + step + all.length) % all.length;
      if (!all[next].disabled) {
        setActive(next);
        return;
      }
    }
  }

  function jump(to: "first" | "last") {
    const items = to === "first" ? all : [...all].reverse();
    const index = items.findIndex((option) => !option.disabled);
    if (index >= 0) {
      setActive(to === "first" ? index : all.length - 1 - index);
    }
  }

  function onKeyDown(event: KeyboardEvent<HTMLButtonElement>) {
    if (!open) {
      if (["Enter", " ", "ArrowDown", "ArrowUp"].includes(event.key)) {
        event.preventDefault();
        openPanel();
      }
      return;
    }
    switch (event.key) {
      case "ArrowDown":
        event.preventDefault();
        move(1);
        break;
      case "ArrowUp":
        event.preventDefault();
        move(-1);
        break;
      case "Home":
        event.preventDefault();
        jump("first");
        break;
      case "End":
        event.preventDefault();
        jump("last");
        break;
      case "Enter":
      case " ":
        event.preventDefault();
        pick(all[active]);
        break;
      case "Escape":
        // AnchoredPanel listens on the document too: close once, here, and keep the focus.
        event.preventDefault();
        event.stopPropagation();
        closePanel(true);
        break;
      case "Tab":
        closePanel();
        break;
      default:
        break;
    }
  }

  /** One heading per named group, in the order it first appears. */
  function groups(): {
    name: string | null;
    items: { option: SelectOption; at: number }[];
  }[] {
    const found: {
      name: string | null;
      items: { option: SelectOption; at: number }[];
    }[] = [];
    const byName = new Map<
      string,
      { name: string | null; items: { option: SelectOption; at: number }[] }
    >();
    all.forEach((option, at) => {
      const name = option.group?.trim() || null;
      if (name === null) {
        found.push({ name, items: [{ option, at }] });
        return;
      }
      const known = byName.get(name);
      if (known) {
        known.items.push({ option, at });
        return;
      }
      const group = { name, items: [{ option, at }] };
      byName.set(name, group);
      found.push(group);
    });
    return found;
  }

  function item(option: SelectOption, at: number) {
    const isSelected = option.value === value;
    return (
      <button
        key={`${at}-${option.value}`}
        type="button"
        role="option"
        id={`${id}-${at}`}
        className={`select__item${at === active ? " is-active" : ""}`}
        aria-selected={isSelected}
        aria-disabled={option.disabled || undefined}
        disabled={option.disabled}
        // A long label truncates in the panel: the tooltip still shows all of it.
        title={
          option.title ??
          (typeof option.label === "string" ? option.label : undefined)
        }
        onMouseEnter={() => setActive(at)}
        onClick={() => pick(option)}
      >
        <span className="select__label">{option.label}</span>
        {isSelected && (
          <Check className="ic select__check" aria-hidden="true" />
        )}
      </button>
    );
  }

  const empty = !selected && value === "" && placeholder !== undefined;
  const labelText = empty ? placeholder : selected ? selected.label : value;

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        className={`dd select${size === "sm" ? " select--sm" : ""}${mono ? " select--mono" : ""}${className ? ` ${className}` : ""}`}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label={label}
        aria-activedescendant={open ? `${id}-${active}` : undefined}
        // The trigger truncates its label: the tooltip keeps the whole value readable.
        title={title ?? (typeof labelText === "string" ? labelText : undefined)}
        disabled={disabled}
        onClick={() => (open ? closePanel() : openPanel())}
        onKeyDown={onKeyDown}
      >
        {icon}
        <span
          className={`select__label${empty ? " select__label--placeholder" : ""}`}
        >
          {labelText}
        </span>
        <CaretDown className="ic select__caret" aria-hidden="true" />
      </button>
      {open && anchor && (
        <AnchoredPanel
          anchor={anchor}
          trigger={trigger}
          className={`select__menu${mono ? " select--mono" : ""}`}
          role="listbox"
          ariaLabel={label}
          onClose={() => closePanel()}
        >
          {groups().map((group, index) =>
            group.name === null ? (
              <Fragment key={`g${index}`}>
                {group.items.map(({ option, at }) => item(option, at))}
              </Fragment>
            ) : (
              <div
                key={`g${index}`}
                className="select__group"
                role="group"
                aria-label={group.name}
              >
                <span className="select__group-name" aria-hidden="true">
                  {group.name}
                </span>
                {group.items.map(({ option, at }) => item(option, at))}
              </div>
            )
          )}
        </AnchoredPanel>
      )}
    </>
  );
}
