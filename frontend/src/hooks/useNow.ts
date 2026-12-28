import { useEffect, useState } from "react";
import { usePageActive } from "./usePageActive";

/** Wall clock refreshed every second while ``live``; drives the elapsed counters. */
export function useNow(live: boolean): number {
  const [nowMs, setNowMs] = useState(() => Date.now());
  const active = usePageActive();
  useEffect(() => {
    if (!live || !active) {
      return;
    }
    const timer = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [live, active]);
  return nowMs;
}
