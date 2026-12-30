import type { DisplayStatus } from "@/globals/ts/types/DataInterfaces";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import { listRuns, resumeRun as resumeRequest } from "@/api/RunsApi";
import type { OpFail } from "@/utils/enums/ActionOps";
import { takeoverOutcome, type TakeoverOutcome } from "./RunsExternalService";
import { isPageActive, subscribePageActive } from "@/hooks/usePageActive";
import i18n from "@/libs/lang/i18n";
import { store } from "@/redux/config/store";
import {
  runsFailed,
  runsReceived,
  runsRemoved,
  runUpdated,
  runUpserted,
} from "@/redux/reducers/RunsReducer";
import { liveState, subscribeLive } from "./LiveFeedService";
import { currentProjectId } from "./RouteService";
export { followRun, getEvents, listRuns } from "@/api/RunsApi";

export function startTime(run: RunSummary): number {
  const parsed = Date.parse(run.started_at);
  return Number.isFinite(parsed) ? parsed : 0;
}

/** Design status derived from the raw status (waiting/idle) and effective status. */
export function displayStatus(run: RunSummary): DisplayStatus {
  if (run.status === "waiting_approval") {
    return "waiting";
  }
  if (run.status === "idle") {
    return "idle";
  }
  if (run.effective_status === "running") {
    return "running";
  }
  if (run.effective_status === "waiting_approval") {
    return "waiting";
  }
  return run.effective_status;
}

/** The run waits for the user: an approval, a question, or an external session whose turn ended. */
export function needsYou(run: RunSummary): boolean {
  const status = displayStatus(run);
  if (status === "waiting" || run.awaiting_reply === true) {
    return true;
  }
  return run.question != null && status !== "running";
}

/** Running and open (idle) runs stay in the Active section. */
export function isActiveStatus(status: DisplayStatus): boolean {
  return status === "running" || status === "waiting" || status === "idle";
}

/**
 * Whether a run counts as active. An external session is only active while
 * it runs or a process still holds it: an idle one with no live pid is closed.
 * A chassis session restored after a server restart (idle, no engine attached) is
 * closed too until a message resumes it.
 */
export function isRunActive(run: RunSummary): boolean {
  if (run.kind === "external") {
    return (
      displayStatus(run) === "running" ||
      run.status === "running" ||
      run.external_pid != null
    );
  }
  if (run.kind === "session" && run.status === "idle" && run.live === false) {
    return false;
  }
  return isActiveStatus(displayStatus(run));
}

/** ``MM:SS`` below an hour, ``H:MM:SS`` above, as in the design's elapsed. */
export function formatClock(seconds: number): string {
  const total = Number.isFinite(seconds) ? Math.max(0, Math.floor(seconds)) : 0;
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const secs = total % 60;
  const pad = (value: number) => String(value).padStart(2, "0");
  return hours > 0
    ? `${hours}:${pad(minutes)}:${pad(secs)}`
    : `${pad(minutes)}:${pad(secs)}`;
}

/** ``H:MM:SS`` local wall-clock time for a start timestamp. */
export function formatClockTime(iso: string | null): string | null {
  if (!iso) {
    return null;
  }
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return null;
  }
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`;
}

/** Human duration used in the completed footer, e.g. ``8m 12s``. */
export function formatElapsed(seconds: number): string {
  const total = Number.isFinite(seconds) ? Math.max(0, Math.floor(seconds)) : 0;
  if (total < 60) {
    return `${total}s`;
  }
  const minutes = Math.floor(total / 60);
  if (minutes < 60) {
    return `${minutes}m ${String(total % 60).padStart(2, "0")}s`;
  }
  const hours = Math.floor(minutes / 60);
  return `${hours}h ${String(minutes % 60).padStart(2, "0")}m`;
}

/** Design row cost, e.g. ``~$1.75``. */
export function formatRowCost(costUsd: number | null): string | null {
  return costUsd === null ? null : `~$${costUsd.toFixed(2)}`;
}

/** Plain cost for metadata grids. */
export function formatUsd(costUsd: number | null): string | null {
  return costUsd === null ? null : `$${costUsd.toFixed(2)}`;
}

/** Title shown in a row: the renamed title when present, else the task id. */
export function runTitle(run: RunSummary): string {
  const title = run.title?.trim();
  return title || run.task;
}

/** Repo name for the sidebar rows and run header. */
export function repoName(path: string | null): string | null {
  if (!path) {
    return null;
  }
  const parts = path.split(/[\\/]+/).filter(Boolean);
  return parts.at(-1) ?? null;
}

/** ``repo@branch`` for the sidebar rows and run header. */
export function repoLabel(run: RunSummary): string | null {
  const name = repoName(run.repo ?? run.cwd);
  if (!name) {
    return null;
  }
  return run.branch ? `${name}@${run.branch}` : name;
}

/** Duration of a finished run in seconds. */
export function runDuration(run: RunSummary): number {
  const started = Date.parse(run.started_at);
  const ended = run.ended_at ? Date.parse(run.ended_at) : Number.NaN;
  if (Number.isFinite(started) && Number.isFinite(ended)) {
    return Math.max(0, (ended - started) / 1000);
  }
  return run.elapsed_s;
}

/**
 * Safety net for when the event stream is not open: while it is, its run digest says when to
 * fetch and this tick does nothing.
 */
export const RUNS_FALLBACK_MS = 60_000;

/** How long a run added by hand survives a list that does not have it yet (the list was read before it existed). */
export const OPTIMISTIC_KEEP_MS = 30_000;

/**
 * The server's list, plus the runs added by hand that it does not have yet. A list read before a
 * session existed can arrive after the session was created and opened; replacing the state with it
 * made the new session vanish (the first session of a project "did not open").
 */
export function mergeOptimistic(
  fetched: RunSummary[],
  current: RunSummary[],
  optimistic: Map<string, number>,
  now = Date.now()
): RunSummary[] {
  const known = new Set(fetched.map((run) => run.run_id));
  for (const id of known) {
    optimistic.delete(id);
  }
  const missing = current.filter((run) => {
    const since = optimistic.get(run.run_id);
    if (since === undefined) {
      return false;
    }
    if (now - since > OPTIMISTIC_KEEP_MS) {
      optimistic.delete(run.run_id);
      return false;
    }
    return true;
  });
  return missing.length > 0 ? [...missing, ...fetched] : fetched;
}

/** Runs put in by hand (a session just created), by when, until the server's list has them. */
const optimistic = new Map<string, number>();
let inFlight = false;
let queued = false;

/** Fetch the run list now, once at a time: a call during a fetch makes it fetch again when it ends. */
export async function refreshRuns(): Promise<void> {
  if (inFlight) {
    queued = true;
    return;
  }
  inFlight = true;
  try {
    do {
      queued = false;
      const next = await listRuns();
      store.dispatch(
        runsReceived({
          runs: mergeOptimistic(next, store.getState().runs.items, optimistic),
          at: Date.now(),
        })
      );
    } while (queued);
  } catch (cause) {
    store.dispatch(
      runsFailed(
        cause instanceof Error
          ? cause.message
          : i18n.t("common:loadErrors.fRuns")
      )
    );
  } finally {
    inFlight = false;
  }
}

/** Insert/replace a run immediately, without waiting for the next fetch. */
export function upsertRun(run: RunSummary): void {
  optimistic.set(run.run_id, Date.now());
  store.dispatch(runUpserted({ run, at: Date.now() }));
}

/**
 * A newer summary of a run, from its own socket. It never adds one: the last summary of a session
 * being deleted (its close) would bring the row back and keep it there.
 */
export function updateRun(run: RunSummary): void {
  store.dispatch(runUpdated({ run, at: Date.now() }));
}

/** The user deleted these runs: they leave the list now. */
export function forgetRuns(runIds: string[]): void {
  runIds.forEach((id) => optimistic.delete(id));
  store.dispatch(runsRemoved(runIds));
}

/**
 * Keep the run list of this project fresh without polling it.
 *
 * The server puts a digest of the project's runs in every event snapshot (meta mtimes, run count,
 * and the log size of live runs), and the snapshot is sent only when something changed: a change
 * of digest is the signal to refetch `/runs`. A slow fallback covers a missed or broken stream. A
 * hidden frame (background browser tab, another project tab) never fetches and catches up when it
 * comes back in front.
 */
function startRunsFeed(): () => void {
  let timer: number | undefined;
  /** The digest the first fetch of this feed already answers; `undefined` until the stream says one. */
  let digest: string | null | undefined;
  const project = currentProjectId();

  const tick = (first = false) => {
    if (isPageActive() && (first || liveState() !== "open")) {
      void refreshRuns();
    }
    timer = window.setTimeout(tick, RUNS_FALLBACK_MS);
  };

  // Back in front (tab switch or browser tab): fetch now.
  const unsubscribeActive = subscribePageActive(() => {
    if (isPageActive()) {
      void refreshRuns();
    }
  });
  const unsubscribeLive = subscribeLive((payload) => {
    const next = project ? (payload.projects?.[project]?.runs ?? null) : null;
    if (next === null || next === digest) {
      return;
    }
    const first = digest === undefined;
    digest = next;
    if (first) {
      return; // the fetch that started the feed covers this digest: no second request on load
    }
    if (isPageActive()) {
      void refreshRuns();
    }
  });
  tick(true);

  return () => {
    window.clearTimeout(timer);
    unsubscribeActive();
    unsubscribeLive();
  };
}

let feedUsers = 0;
let stopFeed: (() => void) | null = null;

/** One feed per document, shared by every component that reads the runs; the last release stops it. */
export function acquireRunsFeed(): () => void {
  feedUsers += 1;
  if (feedUsers === 1) {
    stopFeed = startRunsFeed();
  }
  return () => {
    feedUsers -= 1;
    if (feedUsers === 0) {
      stopFeed?.();
      stopFeed = null;
    }
  };
}

/** Continue an external session in chassis: the new run, a request for the take-over, or `OpRes.fail`. */
export function resumeRun(
  run: RunSummary,
  takeover: boolean
): Promise<RunSummary | TakeoverOutcome | OpFail> {
  return takeoverOutcome(
    () =>
      resumeRequest(
        run.run_id,
        takeover ? { kind: "reasoning", takeover: true } : { kind: "reasoning" }
      ),
    takeover,
    run.external_pid ?? null,
    i18n.t("common:continueExternal.couldNotContinueThe")
  );
}
