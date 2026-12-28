import { useEffect, useMemo } from "react";
import { currentProjectId } from "@/services/RouteService";
import { isEmbedded, tellShell } from "@/services/RouteService";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import { mergeResumed } from "@/services/RunsExternalService";
import {
  markTurnRead,
  turnStamp,
  unreadCount,
} from "@/services/RunsTurnReadService";
import { useTurnRead } from "./useTurnRead";

/**
 * Keeps the read state in step with what is on screen: looking at a session reads its turn, and
 * the shell's tab badge gets the unread count.
 */
export function useReadTracking(
  runs: RunSummary[],
  selectedRun: RunSummary | null
): void {
  const turnRead = useTurnRead();
  const openTurn = selectedRun ? turnStamp(selectedRun) : null;
  useEffect(() => {
    if (selectedRun) {
      markTurnRead(selectedRun);
    }
  }, [selectedRun, openTurn]);

  // The shell's tab badge is the *unread* count: the live one does not know what was read.
  const unread = useMemo(
    () => unreadCount(mergeResumed(runs), turnRead),
    [runs, turnRead]
  );
  useEffect(() => {
    const id = currentProjectId();
    if (id && isEmbedded()) {
      tellShell({ chassis: true, t: "unread", id, count: unread });
    }
  }, [unread]);
}
