import { useEffect, useReducer, useState } from "react";
import type { ChassisEvent } from "@/globals/ts/types/DataInterfaces";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import { getEvents } from "@/services/RunsService";
import { followSession } from "@/services/SessionsService";
import { mergeEvents } from "@/utils/TimelineUtils";
import {
  approvalsReducer,
  type ApprovalCardState,
  type ApprovalAction,
} from "@/services/SessionsApprovalsService";
import { liveTextReducer, type LiveTextAction } from "@/utils/StreamUtils";

const HISTORY_EVENT_LIMIT = 5000;

/**
 * The live state of one session: its events, summary, streaming text and approvals, fed by the
 * session socket and backfilled from the runs API.
 */
export function useSessionStream(runId: string) {
  const [events, setEvents] = useState<ChassisEvent[]>([]);
  const [loadedRun, setLoadedRun] = useState<string | null>(null);
  const [liveSummary, setLiveSummary] = useState<RunSummary | null>(null);
  const [liveText, dispatchLive] = useReducer(liveTextReducer, "");
  const [approvals, dispatchApprovals] = useReducer(
    approvalsReducer,
    [] as ApprovalCardState[]
  );

  const loaded = loadedRun === runId;

  useEffect(() => {
    let active = true;
    const markLoaded = () => {
      if (active) {
        setLoadedRun(runId);
      }
    };
    const close = followSession(runId, {
      onSnapshot: (message) => {
        markLoaded();
        setLiveSummary(message.summary);
        setEvents((current) => mergeEvents(current, message.events));
        dispatchLive({
          type: "events",
          events: message.events,
        } satisfies LiveTextAction);
        dispatchApprovals({
          type: "snapshot",
          approvals: message.approvals,
        } satisfies ApprovalAction);
        dispatchApprovals({
          type: "events",
          events: message.events,
          replay: true,
        } satisfies ApprovalAction);
      },
      onEvents: (incoming) => {
        setEvents((current) => mergeEvents(current, incoming));
        dispatchLive({
          type: "events",
          events: incoming,
        } satisfies LiveTextAction);
        dispatchApprovals({
          type: "events",
          events: incoming,
        } satisfies ApprovalAction);
      },
      onDelta: (text) =>
        dispatchLive({ type: "delta", text } satisfies LiveTextAction),
      onApproval: (approval) =>
        dispatchApprovals({
          type: "approval",
          approval,
        } satisfies ApprovalAction),
      onSummary: (next) => setLiveSummary(next),
    });
    // The socket snapshot only carries the tail; backfill the full log from
    // the runs API since a session is also a run. History does not touch the
    // live block: a delta stream may already be in flight for a newer message
    // and the socket clears it when that message's final text arrives.
    getEvents(runId, -1, HISTORY_EVENT_LIMIT)
      .then((history) => {
        if (!active) {
          return;
        }
        setEvents((current) => mergeEvents(current, history));
        dispatchApprovals({
          type: "events",
          events: history,
          replay: true,
        } satisfies ApprovalAction);
        markLoaded();
      })
      .catch(() => {
        // The live socket still delivers the tail of the log.
        markLoaded();
      });
    return () => {
      active = false;
      close();
    };
  }, [runId]);

  return {
    events,
    loaded,
    liveSummary,
    setLiveSummary,
    liveText,
    approvals,
    dispatchApprovals,
  };
}
