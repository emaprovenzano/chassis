import { useCallback, useState } from "react";
import { clamp } from "@/utils/NumberUtils";

function readStoredWidth(
  storageKey: string,
  fallback: number,
  min: number,
  max: number
): number {
  try {
    const stored = window.localStorage.getItem(storageKey);
    if (stored !== null) {
      const parsed = Number.parseFloat(stored);
      if (Number.isFinite(parsed)) {
        return clamp(parsed, min, max);
      }
    }
  } catch {
    // localStorage can be unavailable (privacy mode, blocked storage).
  }
  return fallback;
}

export function usePanelWidth(
  storageKey: string,
  initialWidth: number,
  minWidth: number,
  maxWidth: number
): [number, (width: number) => void] {
  const [width, setWidth] = useState(() =>
    readStoredWidth(storageKey, initialWidth, minWidth, maxWidth)
  );

  const setPersistedWidth = useCallback(
    (nextWidth: number) => {
      const clamped = clamp(nextWidth, minWidth, maxWidth);
      setWidth(clamped);
      try {
        window.localStorage.setItem(storageKey, String(clamped));
      } catch {
        // Persisting is best-effort.
      }
    },
    [storageKey, minWidth, maxWidth]
  );

  return [width, setPersistedWidth];
}
