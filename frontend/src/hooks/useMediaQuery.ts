import { useCallback, useSyncExternalStore } from "react";

function watch(query: string, listener: () => void): () => void {
  if (typeof window === "undefined" || !window.matchMedia) {
    return () => undefined;
  }
  const media = window.matchMedia(query);
  media.addEventListener("change", listener);
  return () => media.removeEventListener("change", listener);
}

function matches(query: string): boolean {
  if (typeof window === "undefined" || !window.matchMedia) {
    return false;
  }
  return window.matchMedia(query).matches;
}

/** Whether the window matches a media query, read again as the window changes. */
export function useMediaQuery(query: string): boolean {
  const subscribe = useCallback(
    (listener: () => void) => watch(query, listener),
    [query]
  );
  const read = useCallback(() => matches(query), [query]);
  return useSyncExternalStore(subscribe, read, () => false);
}
