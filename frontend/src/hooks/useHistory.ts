import { useCallback, useEffect, useRef, useState } from "react";
import type { ChassisEvent } from "@/globals/ts/types/DataInterfaces";
import type { HistoryPage } from "@/globals/ts/types/ResInterfaces";
import { getSessionHistory } from "@/services/SessionsService";

export interface SessionHistory {
  /** Pages of earlier events; the first page is the oldest. Seqs are namespaced by the backend. */
  pages: ChassisEvent[][];
  hasMore: boolean;
  loading: boolean;
  loadMore: () => void;
}

/**
 * Earlier conversation of a resumed/taken-over session: the newest 20 messages on
 * open, older ones on demand. Sessions without an earlier source stay empty.
 */
export function useHistory(sessionId: string): SessionHistory {
  const [pages, setPages] = useState<ChassisEvent[][]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const active = useRef(true);

  const receive = useCallback((page: HistoryPage | null) => {
    if (!active.current) {
      return;
    }
    if (page && page.events.length > 0) {
      setPages((current) => [page.events, ...current]);
    }
    setCursor(page?.next_cursor ?? null);
    setLoading(false);
  }, []);

  useEffect(() => {
    active.current = true;
    // No earlier history (or no endpoint): the session just starts here.
    getSessionHistory(sessionId).then(receive, () => receive(null));
    return () => {
      active.current = false;
    };
  }, [sessionId, receive]);

  const loadMore = useCallback(() => {
    if (cursor === null || loading) {
      return;
    }
    setLoading(true);
    getSessionHistory(sessionId, cursor).then(receive, () => receive(null));
  }, [cursor, loading, sessionId, receive]);

  return { pages, hasMore: cursor !== null, loading, loadMore };
}
