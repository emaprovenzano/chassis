import "./Modal.scss";
import { useEffect, useRef, type ComponentProps, type RefObject } from "react";
import { createPortal } from "react-dom";

interface ModalProps extends ComponentProps<"div"> {
  /** `dialog` sizes to its text (confirm, notices); `action` pins a header and a footer, and only the body scrolls. */
  variant?: "dialog" | "action";
  /** Called when the backdrop is pressed or Escape is; leave out for a dialog that cannot be dismissed. */
  onClose?: () => void;
  overlayClassName?: string;
}

/**
 * Keep the shell's height at its content's; each change slides to the new height. The height lives
 * in `--modal-h`, so a stylesheet rule with a higher specificity (a full-screen sheet) still wins.
 */
function useFitHeight(ref: RefObject<HTMLDivElement | null>) {
  useEffect(() => {
    const shell = ref.current;
    if (!shell) {
      return;
    }
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)");
    let frame = 0;
    let timer = 0;
    let last: number | null = null;

    function settle() {
      window.clearTimeout(timer);
      shell?.removeAttribute("data-resizing");
    }

    function fit() {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        if (!shell) {
          return;
        }
        // The natural height (the CSS max-height still caps it), then back to where it was.
        const before = shell.offsetHeight;
        shell.style.transition = "none";
        shell.style.setProperty("--modal-h", "auto");
        const next = shell.offsetHeight;
        shell.style.setProperty("--modal-h", `${before}px`);
        if (last === null || reduced.matches || next === before) {
          shell.style.setProperty("--modal-h", `${next}px`);
          if (reduced.matches) {
            shell.style.transition = "none";
          } else {
            void shell.offsetHeight;
            shell.style.transition = "";
          }
          settle();
        } else {
          void shell.offsetHeight; // the starting height is painted before the new one is set
          shell.style.transition = "";
          shell.setAttribute("data-resizing", "");
          shell.style.setProperty("--modal-h", `${next}px`);
          window.clearTimeout(timer);
          timer = window.setTimeout(settle, 400);
        }
        last = next;
      });
    }

    const mutations = new MutationObserver(fit);
    mutations.observe(shell, {
      childList: true,
      subtree: true,
      characterData: true,
    });
    window.addEventListener("resize", fit);
    shell.addEventListener("transitionend", settle);
    fit();
    return () => {
      cancelAnimationFrame(frame);
      window.clearTimeout(timer);
      mutations.disconnect();
      window.removeEventListener("resize", fit);
      shell.removeEventListener("transitionend", settle);
    };
  }, [ref]);
}

/** The open dismissible modals, the last one on top: Escape closes only that one. */
const open: object[] = [];

/** The overlay and the shell of every modal; the header, body and footer go inside as children. */
export default function Modal({
  variant = "dialog",
  onClose,
  overlayClassName,
  className,
  role = "dialog",
  ...rest
}: ModalProps) {
  const shellRef = useRef<HTMLDivElement>(null);
  useFitHeight(shellRef);
  useEffect(() => {
    if (!onClose) {
      return;
    }
    const token = {};
    open.push(token);
    function onKey(event: KeyboardEvent) {
      if (
        event.key === "Escape" &&
        !event.defaultPrevented &&
        open[open.length - 1] === token
      ) {
        onClose?.();
      }
    }
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      open.splice(open.indexOf(token), 1);
    };
  }, [onClose]);
  const overlay = ["modal-overlay", overlayClassName].filter(Boolean).join(" ");
  const shell = ["modal", variant === "action" && "modal--action", className]
    .filter(Boolean)
    .join(" ");
  return createPortal(
    <div
      className={overlay}
      onMouseDown={(event) => {
        if (onClose && event.target === event.currentTarget) {
          onClose();
        }
      }}
    >
      <div
        ref={shellRef}
        className={shell}
        role={role}
        aria-modal="true"
        {...rest}
      />
    </div>,
    document.body
  );
}
