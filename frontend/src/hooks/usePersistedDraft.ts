import { useCallback, useEffect, useRef, useState } from "react";
import { currentProjectId } from "@/services/RouteService";
import { DRAFT_SAVE_MS } from "@/utils/DraftUtils";

const BASE = "chassis.draft.";

/** Drafts belong to a project: every project shares the origin's storage. */
function prefix(projectId: string | null = currentProjectId()): string {
  return projectId ? `${BASE}${projectId}.` : BASE;
}

function load(key: string): string {
  try {
    return window.localStorage.getItem(prefix() + key) ?? "";
  } catch {
    return "";
  }
}

function store(key: string, text: string, projectId?: string | null): void {
  try {
    if (text) {
      window.localStorage.setItem(prefix(projectId) + key, text);
    } else {
      window.localStorage.removeItem(prefix(projectId) + key);
    }
  } catch {
    // Storage may be unavailable (private mode, quota); drafts are best effort.
  }
}

/** Write the draft of a session of another project than the page's (the shell, at the end of the onboarding). */
export function saveDraftFor(
  projectId: string,
  key: string,
  text: string
): void {
  store(key, text, projectId);
}

/**
 * Draft text kept in localStorage under `key`. Writes are debounced and flushed on
 * unmount; an empty draft removes the entry. `fallback` is the text shown when nothing is stored.
 * The component must remount when `key` changes.
 */
export function usePersistedDraft(
  key: string,
  fallback = ""
): [string, (text: string) => void] {
  const [draft, setDraftState] = useState(() => load(key) || fallback);
  const latest = useRef(draft);
  const timer = useRef<number | undefined>(undefined);

  const setDraft = useCallback(
    (text: string) => {
      latest.current = text;
      setDraftState(text);
      window.clearTimeout(timer.current);
      if (text) {
        timer.current = window.setTimeout(
          () => store(key, latest.current),
          DRAFT_SAVE_MS
        );
      } else {
        store(key, "");
      }
    },
    [key]
  );

  useEffect(
    () => () => {
      window.clearTimeout(timer.current);
      store(key, latest.current);
    },
    [key]
  );

  return [draft, setDraft];
}
