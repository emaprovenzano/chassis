import { currentProjectId } from "@/services/RouteService";

const storageKey = () => {
  const id = currentProjectId();
  return id ? `chassis.recents.${id}` : "chassis.recents";
};
const MAX_STORED = 20;

/** Recents are keyed `run:<id>`, `file:<path>` or `memory:<path>`, newest first. */
export function loadRecents(): string[] {
  try {
    const parsed: unknown = JSON.parse(
      window.localStorage.getItem(storageKey()) ?? "[]"
    );
    return Array.isArray(parsed)
      ? parsed.filter((entry): entry is string => typeof entry === "string")
      : [];
  } catch {
    return [];
  }
}

export function recordOpened(key: string): void {
  try {
    const next = [key, ...loadRecents().filter((entry) => entry !== key)].slice(
      0,
      MAX_STORED
    );
    window.localStorage.setItem(storageKey(), JSON.stringify(next));
  } catch {
    // Storage may be unavailable (private mode, quota); recents are best effort.
  }
}
