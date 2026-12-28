import type { TabAction } from "@/globals/ts/types/DataInterfaces";

/**
 * Tab shortcuts that stay clear of the browser's own (Ctrl+W, Ctrl+Tab, Alt+digit): Ctrl+Alt+1..9
 * or Alt+Shift+1..9 (1 is Home, 2.. the open projects) and Ctrl+Alt+W or Alt+Shift+W to close.
 */
export function tabAction(event: KeyboardEvent): TabAction | null {
  const ctrlAlt =
    event.ctrlKey && event.altKey && !event.shiftKey && !event.metaKey;
  const altShift =
    event.altKey && event.shiftKey && !event.ctrlKey && !event.metaKey;
  if (!ctrlAlt && !altShift) {
    return null;
  }
  const digit = /^Digit([1-9])$/.exec(event.code);
  if (digit) {
    return { kind: "goto", n: Number(digit[1]) };
  }
  return event.code === "KeyW" ? { kind: "close" } : null;
}
