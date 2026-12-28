import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type CSSProperties,
  type KeyboardEventHandler,
  type ReactNode,
} from "react";
import { createPortal } from "react-dom";
import { placeMenu, type Anchor } from "@/utils/PlaceMenuUtils";

interface AnchoredPanelProps {
  /** The trigger's box, measured by the caller when it opens the panel. */
  anchor: Anchor;
  /**
   * The trigger itself, when it is still on the page: the panel measures it again on resize and
   * treats a click on it as its own (the trigger toggles the panel, it does not close it first).
   */
  trigger?: HTMLElement | null;
  className?: string;
  role?: string;
  ariaLabel?: string;
  /**
   * `panel`: the panel scrolls itself (a short list of buttons). `body`: the panel clips and one
   * child scrolls (a search field and a footer stay put while the list moves).
   */
  scroll?: "panel" | "body";
  /** Called on Esc and on a click outside the panel and its trigger. */
  onClose: () => void;
  onKeyDown?: KeyboardEventHandler<HTMLDivElement>;
  children: ReactNode;
}

function boxOf(element: HTMLElement | null | undefined): Anchor | null {
  if (!element) {
    return null;
  }
  const box = element.getBoundingClientRect();
  return { left: box.left, top: box.top, right: box.right, bottom: box.bottom };
}

/**
 * A floating panel: in a body portal (so no `overflow` of a strip or a card can clip it), placed
 * under its trigger, flipped up when there is no room below, clamped inside the viewport and
 * scrollable when it is taller than the space it has. It follows the trigger when the window is
 * resized, so a panel opened at one size never stays at the coordinates of another.
 */
export default function AnchoredPanel({
  anchor,
  trigger,
  className,
  role = "menu",
  ariaLabel,
  scroll = "panel",
  onClose,
  onKeyDown,
  children,
}: AnchoredPanelProps) {
  const ref = useRef<HTMLDivElement>(null);
  const [style, setStyle] = useState<CSSProperties>({
    position: "fixed",
    left: anchor.left,
    top: anchor.bottom + 4,
    visibility: "hidden",
  });

  const place = useCallback(() => {
    const element = ref.current;
    if (!element) {
      return;
    }
    const box = boxOf(trigger) ?? anchor;
    // The natural size with the border. `getBoundingClientRect` is scaled by the opening
    // animation (a menu short by that much shows a scrollbar), so the layout sizes are used:
    // `offsetHeight` is already clamped by the last maxHeight, while `scrollHeight` still knows
    // how tall the content is (it leaves the border out, which `offsetHeight - clientHeight` is).
    const size = {
      width: element.offsetWidth,
      height:
        element.scrollHeight + element.offsetHeight - element.clientHeight,
    };
    const placed = placeMenu(box, size, {
      width: window.innerWidth,
      height: window.innerHeight,
    });
    setStyle({
      position: "fixed",
      left: placed.left,
      top: placed.top,
      maxHeight: placed.maxHeight,
      overflowY: scroll === "panel" ? "auto" : "hidden",
      visibility: "visible",
    });
  }, [anchor, trigger, scroll]);

  useLayoutEffect(() => {
    place();
  }, [place]);

  useEffect(() => {
    let frame = 0;
    function onResize() {
      cancelAnimationFrame(frame);
      // After the resize the layout has moved the trigger; measure then, not before.
      frame = requestAnimationFrame(place);
    }
    window.addEventListener("resize", onResize);
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("resize", onResize);
    };
  }, [place]);

  useEffect(() => {
    function away(event: MouseEvent) {
      const target = event.target as Node;
      if (ref.current?.contains(target) || trigger?.contains(target)) {
        return;
      }
      onClose();
    }
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") {
        onClose();
      }
    }
    // A click inside the project frame never reaches this document: the window losing focus is
    // the signal that the user went elsewhere (into the frame, another app, another window).
    function onBlur() {
      onClose();
    }
    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", onKey);
    window.addEventListener("blur", onBlur);
    return () => {
      document.removeEventListener("mousedown", away);
      document.removeEventListener("keydown", onKey);
      window.removeEventListener("blur", onBlur);
    };
  }, [onClose, trigger]);

  return createPortal(
    <div
      ref={ref}
      className={className}
      role={role}
      aria-label={ariaLabel}
      style={style}
      onKeyDown={onKeyDown}
    >
      {children}
    </div>,
    document.body
  );
}
