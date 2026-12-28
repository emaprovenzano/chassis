import { useCallback, useEffect, useState } from "react";
import { USER_PREFIX } from "@/services/MemoryService";
import type {
  MemoryFileInfo,
  SyncStatus,
} from "@/globals/ts/types/DataInterfaces";
import {
  fetchMemory,
  fetchStagingNotes,
  fetchUserMemory,
} from "@/services/MemoryService";
import { isPageActive, subscribePageActive } from "@/hooks/usePageActive";
import i18n from "@/libs/lang/i18n";

export interface MemoryIndex {
  /** Project files first, then the user's; each file carries its scope. */
  files: MemoryFileInfo[];
  error: string | null;
  /** Agent proposals waiting for the user's Confirm or Reject. */
  userPending: number;
  /** Notes of the project's staging queue waiting for review (up to `QUEUE_COUNT_LIMIT`). */
  queuePending: number;
  userSync: SyncStatus | null;
  refresh: () => void;
}

interface State {
  files: MemoryFileInfo[];
  error: string | null;
  userPending: number;
  userSync: SyncStatus | null;
}

export const QUEUE_COUNT_LIMIT = 100;
const QUEUE_REFRESH_MS = 30_000;

const EMPTY: State = { files: [], error: null, userPending: 0, userSync: null };

/** Memory listing of both scopes, loaded once in App so the palette can use it too. */
export function useMemoryIndex(): MemoryIndex {
  const [state, setState] = useState<State>(EMPTY);
  const [version, setVersion] = useState(0);
  const [queuePending, setQueuePending] = useState(0);
  const refresh = useCallback(() => setVersion((value) => value + 1), []);
  // Agents queue notes while the user works elsewhere: count again now, on focus and every 30 s.
  useEffect(() => {
    let active = true;
    const count = () => {
      if (!isPageActive()) {
        return;
      }
      fetchStagingNotes({ status: "pending", limit: QUEUE_COUNT_LIMIT }).then(
        (list) =>
          active && setQueuePending(Array.isArray(list) ? list.length : 0),
        () => active && setQueuePending(0)
      );
    };
    count();
    const timer = window.setInterval(count, QUEUE_REFRESH_MS);
    const unsubscribe = subscribePageActive(count);
    return () => {
      active = false;
      window.clearInterval(timer);
      unsubscribe();
    };
  }, [version]);
  useEffect(() => {
    let active = true;
    const project = fetchMemory().then(
      (listing) => ({
        files: (Array.isArray(listing?.files) ? listing.files : []).map(
          (file): MemoryFileInfo => ({ ...file, scope: "project" })
        ),
        error: null as string | null,
      }),
      (cause) => ({
        files: [] as MemoryFileInfo[],
        error:
          cause instanceof Error
            ? cause.message
            : i18n.t("common:loadErrors.fMemory"),
      })
    );
    const user = fetchUserMemory().then(
      (listing) => ({
        files: (Array.isArray(listing?.files) ? listing.files : []).map(
          (file): MemoryFileInfo => ({
            ...file,
            scope: "user",
            path: `${USER_PREFIX}${file.path}`,
          })
        ),
        pending: listing?.pending ?? 0,
        sync: listing?.sync ?? null,
      }),
      () => ({
        files: [] as MemoryFileInfo[],
        pending: 0,
        sync: null as SyncStatus | null,
      })
    );
    void Promise.all([project, user]).then(([p, u]) => {
      if (active) {
        setState({
          files: [...p.files, ...u.files],
          error: p.error,
          userPending: u.pending,
          userSync: u.sync,
        });
      }
    });
    return () => {
      active = false;
    };
  }, [version]);
  return { ...state, queuePending, refresh };
}
