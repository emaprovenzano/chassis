import { useCallback, useEffect, useRef, useState } from "react";
import type {
  ConnectionInfo,
  UsageResponse,
} from "@/globals/ts/types/ResInterfaces";
import { getUsage } from "@/services/UsageService";
import {
  USAGE_POLL_MS,
  USAGE_REFRESH_MS,
  USAGE_REFRESH_TRIES,
  buildUsageBlocks,
  type UsageBlockData,
} from "@/services/UsageService";
import { isPageActive } from "./usePageActive";

const CACHE_KEY = "chassis.usage.last";

/** The last response, kept in the browser so the figures show at once and survive an outage. */
function loadCached(): UsageResponse | null {
  try {
    const parsed: unknown = JSON.parse(
      window.localStorage.getItem(CACHE_KEY) ?? "null"
    );
    if (
      parsed !== null &&
      typeof parsed === "object" &&
      Array.isArray((parsed as UsageResponse).connections)
    ) {
      return parsed as UsageResponse;
    }
  } catch {
    // Unreadable or no storage: start empty.
  }
  return null;
}

function saveCached(usage: UsageResponse): void {
  try {
    window.localStorage.setItem(CACHE_KEY, JSON.stringify(usage));
  } catch {
    // Best effort.
  }
}

/**
 * The usage figures as blocks: read from ``/api/usage`` on load, when a turn starts or ends, when
 * another session opens, and every minute while an agent works; the last response is kept in the browser, shown at once as last known, and always
 * overwritten by a newer one.
 */
export function useUsage(
  connections: ConnectionInfo[] = [],
  busy = true,
  activeConnection: string | null = null
): UsageBlockData[] {
  const [usage, setUsage] = useState<UsageResponse | null>(loadCached);
  const [live, setLive] = useState(false);
  const [nowMs, setNowMs] = useState(() => Date.now());
  const aliveRef = useRef(true);
  const seriesRef = useRef(false);
  const timerRef = useRef<number | null>(null);
  const loadRef = useRef<(tries: number) => void>(() => undefined);

  const load = useCallback((tries: number) => {
    seriesRef.current = true;
    void getUsage().then(
      (next) => {
        if (!aliveRef.current) {
          return;
        }
        setUsage(next);
        setLive(true);
        saveCached(next);
        setNowMs(Date.now());
        if (next.refreshing === true && tries < USAGE_REFRESH_TRIES) {
          timerRef.current = window.setTimeout(() => {
            timerRef.current = null;
            loadRef.current(tries + 1);
          }, USAGE_REFRESH_MS);
        } else {
          seriesRef.current = false;
        }
      },
      () => {
        seriesRef.current = false;
      }
    );
  }, []);

  useEffect(() => {
    loadRef.current = load;
  }, [load]);

  const startSeries = useCallback(() => {
    if (!aliveRef.current || seriesRef.current) {
      return;
    }
    load(0);
  }, [load]);

  useEffect(() => {
    aliveRef.current = true;
    startSeries();
    return () => {
      aliveRef.current = false;
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
        timerRef.current = null;
      }
      seriesRef.current = false;
    };
  }, [startSeries]);

  // The clock alone (no request): a window whose reset passes while nothing runs shows a dash.
  useEffect(() => {
    const timer = window.setInterval(() => setNowMs(Date.now()), USAGE_POLL_MS);
    return () => window.clearInterval(timer);
  }, []);

  // A turn that starts or ends, or another session opened: read now, not at the next minute.
  useEffect(() => {
    startSeries();
  }, [busy, activeConnection, startSeries]);

  // Plan usage only moves while an agent works: no polling on an idle window.
  useEffect(() => {
    if (!busy) {
      return;
    }
    const timer = window.setInterval(() => {
      if (!isPageActive()) {
        return;
      }
      startSeries();
    }, USAGE_POLL_MS);
    return () => window.clearInterval(timer);
  }, [busy, startSeries]);

  // Figures that came from the browser copy are shown as last known until the server answers.
  return buildUsageBlocks(usage, connections, nowMs).map((block) =>
    live ? block : { ...block, stale: true }
  );
}
