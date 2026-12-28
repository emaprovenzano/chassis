import type {
  ChassisEvent,
  RunFollowHandlers,
  RunStreamMessage,
} from "@/globals/ts/types/DataInterfaces";
import type { ResumeRequest } from "@/globals/ts/types/ReqInterfaces";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import { apiGet, apiPost } from "./config/apiClient";
import { followSocket } from "./FollowApi";

const DEFAULT_EVENT_LIMIT = 500;

function runPath(runId: string, suffix = ""): string {
  return `/api/runs/${encodeURIComponent(runId)}${suffix}`;
}

export function listRuns(): Promise<RunSummary[]> {
  return apiGet<RunSummary[]>("/api/runs");
}

export function getEvents(
  runId: string,
  after = -1,
  limit = DEFAULT_EVENT_LIMIT
): Promise<ChassisEvent[]> {
  return apiGet<ChassisEvent[]>(
    `${runPath(runId, "/events")}?after=${after}&limit=${limit}`
  );
}

/** Mark an error/lost run as done without touching its files. */
export function markRunDone(runId: string): Promise<unknown> {
  return apiPost<unknown>(runPath(runId, "/mark-done"));
}

/** Continue an external session in chassis; 409 when it is open elsewhere. */
export function resumeRun(
  runId: string,
  request: ResumeRequest = {}
): Promise<RunSummary> {
  return apiPost<RunSummary>(runPath(runId, "/resume"), request);
}

function isStreamMessage(value: unknown): value is RunStreamMessage {
  if (value === null || typeof value !== "object") {
    return false;
  }
  const type = (value as { type?: unknown }).type;
  return type === "snapshot" || type === "events" || type === "summary";
}

/** Follow a run over its WebSocket; see :func:`followSocket` for reconnect rules. */
export function followRun(
  runId: string,
  handlers: RunFollowHandlers
): () => void {
  return followSocket(`/ws/runs/${encodeURIComponent(runId)}`, {
    onMessage: (value) => {
      if (!isStreamMessage(value)) {
        return;
      }
      if (value.type === "snapshot") {
        handlers.onSnapshot?.(value);
      } else if (value.type === "events") {
        handlers.onEvents?.(value.events);
      } else {
        handlers.onSummary?.(value.summary);
      }
    },
    onStateChange: handlers.onStateChange,
  });
}
