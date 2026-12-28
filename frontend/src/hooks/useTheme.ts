import { useCallback, useSyncExternalStore } from "react";

export type Theme = "light" | "dark";

const STORAGE_KEY = "chassis.theme";

function systemTheme(): Theme {
  return window.matchMedia("(prefers-color-scheme: dark)").matches
    ? "dark"
    : "light";
}

/** The theme the user last saved; the system one until then. */
function storedTheme(): Theme | null {
  try {
    const saved = window.localStorage.getItem(STORAGE_KEY);
    return saved === "light" || saved === "dark" ? saved : null;
  } catch {
    return null;
  }
}

/** One theme per document, shared by every hook user (the app root applies it, Settings sets it). */
let current: Theme | null = null;
const listeners = new Set<() => void>();

function getTheme(): Theme {
  current ??= storedTheme() ?? systemTheme();
  return current;
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

function save(next: Theme): void {
  current = next;
  try {
    window.localStorage.setItem(STORAGE_KEY, next);
  } catch {
    // No storage: the choice lasts until the page reloads.
  }
  listeners.forEach((listener) => listener());
}

// The shell and every project frame are separate documents: a theme saved in one reaches the others.
if (typeof window !== "undefined") {
  window.addEventListener("storage", (event) => {
    if (event.key === STORAGE_KEY && storedTheme() !== null) {
      current = storedTheme();
      listeners.forEach((listener) => listener());
    }
  });
}

/**
 * The interface theme. It follows the system until the user saves one in Settings › Generale
 * (nothing applies before Salva), and the saved one survives a reload.
 */
export function useTheme(): {
  theme: Theme;
  setTheme: (next: Theme) => void;
  toggleTheme: () => void;
} {
  const theme = useSyncExternalStore(subscribe, getTheme);
  const setTheme = useCallback((next: Theme) => save(next), []);
  const toggleTheme = useCallback(
    () => save(getTheme() === "dark" ? "light" : "dark"),
    []
  );
  return { theme, setTheme, toggleTheme };
}
