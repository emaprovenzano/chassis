import { useCallback, useState } from "react";

function readStored(storageKey: string, initial: boolean): boolean {
  try {
    const stored = window.localStorage.getItem(storageKey);
    return stored === null ? initial : stored === "1";
  } catch {
    return initial;
  }
}

/** Whether a side panel is expanded, remembered per device (the browser's storage). */
export function usePanelOpen(
  storageKey: string,
  initial = true
): [boolean, (open: boolean) => void] {
  const [open, setOpen] = useState(() => readStored(storageKey, initial));
  const set = useCallback(
    (next: boolean) => {
      setOpen(next);
      try {
        window.localStorage.setItem(storageKey, next ? "1" : "0");
      } catch {
        // storage unavailable: the choice lasts until the page is reloaded
      }
    },
    [storageKey]
  );
  return [open, set];
}
