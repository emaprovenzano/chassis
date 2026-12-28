import { useCallback, useState } from "react";
import {
  fetchWorkingSessions,
  shutdownServer,
  type WorkingSession,
} from "@/services/ServerService";

/**
 * The controlled stop, asked first: `confirm` holds the sessions the dialog names (null while it
 * is closed). Settings › Server and the chassis window's close request share it.
 */
export function useStopServer() {
  const [confirm, setConfirm] = useState<WorkingSession[] | null>(null);
  const [stopState, setStopState] = useState<"idle" | "stopped" | "error">(
    "idle"
  );

  const stop = useCallback(async () => {
    setConfirm(null);
    try {
      await shutdownServer();
      setStopState("stopped");
    } catch {
      setStopState("error");
    }
  }, []);

  const ask = useCallback(async () => {
    setConfirm(
      await fetchWorkingSessions().then(
        (found) => found.sessions,
        () => []
      )
    );
  }, []);

  const cancel = useCallback(() => setConfirm(null), []);

  return { confirm, stopState, ask, stop, cancel };
}
