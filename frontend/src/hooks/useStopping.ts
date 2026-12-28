import { useEffect, useState } from "react";
import {
  subscribeLiveState,
  subscribeStopping,
  type StopState,
} from "@/services/LiveFeedService";

/**
 * The controlled stop as the server pushes it: `state` is the step in progress (null while the
 * server runs normally) and `gone` is set when the stream is lost after a stop began, which means
 * the server has exited.
 */
export function useStopping(): { state: StopState | null; gone: boolean } {
  const [state, setState] = useState<StopState | null>(null);
  const [gone, setGone] = useState(false);
  useEffect(() => subscribeStopping(setState), []);
  useEffect(
    () =>
      subscribeLiveState((next) => {
        if (next === "error") {
          setGone(true);
        }
      }),
    []
  );
  return { state, gone: gone && state !== null };
}
