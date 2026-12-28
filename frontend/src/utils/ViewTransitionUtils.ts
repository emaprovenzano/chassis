import { flushSync } from "react-dom";

/**
 * Run a DOM update inside a view transition when the webview has one.
 * `startViewTransition` captures the DOM when its callback returns, so React must commit the
 * update inside it: `flushSync` does that.
 */
export function withViewTransition(update: () => void): void {
  const reduced =
    typeof window !== "undefined" &&
    window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  const doc = document as Document & {
    startViewTransition?: (callback: () => void) => unknown;
  };
  if (reduced || typeof doc.startViewTransition !== "function") {
    update();
    return;
  }
  doc.startViewTransition(() => flushSync(update));
}
