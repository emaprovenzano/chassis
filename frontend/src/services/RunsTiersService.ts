import type {
  IdleCloseSeconds,
  RunSummary,
} from "@/globals/ts/types/ResInterfaces";
import { displayStatus, isRunActive, needsYou, startTime } from "./RunsService";

/** Closed orchestrators listed under Earlier in the sidebar. */
export const EARLIER_ORCHESTRATOR_LIMIT = 5;
/** Closed sub-shells listed in the Sub-shells tab. */
export const ORCHESTRATOR_PALETTE_SIZE = 6;

/** Stable palette slot (1-based, matching ``--orch-N`` in tokens.css) for a run id. */
export function orchestratorColorIndex(runId: string): number {
  let hash = 0;
  for (let index = 0; index < runId.length; index += 1) {
    hash = (hash * 31 + runId.charCodeAt(index)) >>> 0;
  }
  return (hash % ORCHESTRATOR_PALETTE_SIZE) + 1;
}

export function orchestratorColor(runId: string): string {
  return `var(--orch-${orchestratorColorIndex(runId)})`;
}

/** Runs the sidebar never lists: internal ones, and the memory flushes of the removed flow. */
export function isHidden(run: RunSummary): boolean {
  return run.hidden === true || run.kind === "memflush";
}

/** An interactive worker session (not a run of the removed tmux dispatcher). */
export function isWorkerSession(run: RunSummary): boolean {
  if (run.kind !== "session" || isHidden(run)) {
    return false;
  }
  return run.session_kind
    ? run.session_kind === "worker"
    : run.tier !== "orchestrator";
}

/** A worker with no parent: started by hand, so it belongs in the left column. */
export function isParentlessWorker(run: RunSummary): boolean {
  return isWorkerSession(run) && run.parent === null;
}

export function isOrchestrator(run: RunSummary): boolean {
  return !isHidden(run) && run.tier === "orchestrator";
}

/** Active runs first, then newest start time. */
function sortRecent(runs: RunSummary[]): RunSummary[] {
  return [...runs].sort((left, right) => {
    const byActive = Number(isRunActive(right)) - Number(isRunActive(left));
    return byActive !== 0 ? byActive : startTime(right) - startTime(left);
  });
}

/** Closest orchestrator among the run's ancestors. */
function findOrchestrator(
  run: RunSummary,
  byId: Map<string, RunSummary>
): RunSummary | null {
  const seen = new Set<string>([run.run_id]);
  let parentId = run.parent;
  while (parentId && !seen.has(parentId)) {
    seen.add(parentId);
    const parent = byId.get(parentId);
    if (!parent) {
      return null;
    }
    if (isOrchestrator(parent)) {
      return parent;
    }
    parentId = parent.parent;
  }
  return null;
}

export interface OrchestratorLists {
  /** Open orchestrators, newest first. */
  active: RunSummary[];
  /** The most recent closed orchestrators. */
  earlier: RunSummary[];
}

export function buildOrchestratorLists(
  runs: RunSummary[],
  earlierLimit = EARLIER_ORCHESTRATOR_LIMIT
): OrchestratorLists {
  const orchestrators = sortRecent(runs.filter(isOrchestrator));
  return {
    active: orchestrators.filter(isRunActive),
    earlier: orchestrators
      .filter((run) => !isRunActive(run))
      .slice(0, earlierLimit),
  };
}

export interface OrchestratorGroups {
  /** Open orchestrators waiting for the user (approval or question). */
  needs: RunSummary[];
  /** The other open orchestrators. */
  working: RunSummary[];
  earlier: RunSummary[];
}

/** Splits the sidebar lists so the sessions that wait on the user come first. */
export function groupOrchestrators(
  lists: OrchestratorLists
): OrchestratorGroups {
  return {
    needs: lists.active.filter(needsYou),
    working: lists.active.filter((run) => !needsYou(run)),
    earlier: lists.earlier,
  };
}

export interface RecapGroup {
  orchestrator: RunSummary;
  subShells: RunSummary[];
}

/** Every orchestrator, newest first, with all its sub-shells (newest first). */
export function buildRecap(runs: RunSummary[]): {
  groups: RecapGroup[];
  /** Workers whose orchestrator is not found. */
  workers: RunSummary[];
  /** Any other visible run whose orchestrator is not found (not a worker session). */
  others: RunSummary[];
} {
  const byId = new Map(runs.map((run) => [run.run_id, run]));
  const newest = (left: RunSummary, right: RunSummary) =>
    startTime(right) - startTime(left);
  const subShells = runs
    .filter((run) => !isOrchestrator(run) && !isHidden(run))
    .sort(newest);
  const groups = runs
    .filter(isOrchestrator)
    .sort(newest)
    .map((orchestrator) => ({
      orchestrator,
      subShells: subShells.filter(
        (run) => findOrchestrator(run, byId)?.run_id === orchestrator.run_id
      ),
    }));
  const unowned = subShells.filter(
    (run) => findOrchestrator(run, byId) === null
  );
  return {
    groups,
    workers: unowned.filter(isWorkerSession),
    others: unowned.filter((run) => !isWorkerSession(run)),
  };
}

/**
 * Idle time after which a session leaves its sidebar section for Recenti: the time after
 * which the server closes it. The server sends it with the settings; these values are only what
 * the sidebar uses until they arrive.
 */
export interface IdleLimits {
  orchestratorMs: number;
  workerMs: number;
}
export const DEFAULT_IDLE_LIMITS: IdleLimits = {
  orchestratorMs: 12 * 60 * 60_000,
  workerMs: 30 * 60_000,
};

/** The limits from the server's ``idle_close_s`` (seconds), the defaults before it is known. */
export function idleLimits(sent?: IdleCloseSeconds): IdleLimits {
  return sent
    ? { orchestratorMs: sent.orchestrator * 1000, workerMs: sent.worker * 1000 }
    : DEFAULT_IDLE_LIMITS;
}
/** Sessions listed under Recenti, by title only. */
export const RECENT_LIMIT = 5;

/** When the session last did something: its log, else its end, else its start. */
export function lastActive(run: RunSummary): number {
  for (const value of [run.last_active_at, run.ended_at]) {
    const parsed = value ? Date.parse(value) : NaN;
    if (Number.isFinite(parsed)) {
      return parsed;
    }
  }
  return startTime(run);
}

/** Still in its section: working or waiting for the user, else not archived and recently active. */
function inSection(run: RunSummary, idleMs: number, nowMs: number): boolean {
  const status = displayStatus(run);
  if (status === "running" || status === "waiting") {
    return true;
  }
  return !run.archived && nowMs - lastActive(run) < idleMs;
}

/** Open orchestrators waiting for the user: eyebrow text, Activity tab and rail badge. */
export interface SidebarLists {
  /** Reasoning sessions in their section, the ones waiting for the user first. */
  orchestratorNeeds: RunSummary[];
  orchestratorWorking: RunSummary[];
  /** Worker sessions with no parent in their section, newest first. */
  workers: RunSummary[];
  /** The sessions that left their section (idle too long or archived), latest activity first. */
  recent: RunSummary[];
}

/** The left column: Orchestratore and Worker on top, Recenti at the bottom. */
export function buildSidebarLists(
  runs: RunSummary[],
  nowMs = Date.now(),
  recentLimit = RECENT_LIMIT,
  limits = DEFAULT_IDLE_LIMITS
): SidebarLists {
  const visible = runs.filter((run) => !isHidden(run));
  const orchestrators = sortRecent(visible.filter(isOrchestrator));
  const workers = sortRecent(visible.filter(isParentlessWorker));
  const kept = new Set(
    [
      ...orchestrators.filter((run) =>
        inSection(run, limits.orchestratorMs, nowMs)
      ),
      ...workers.filter((run) => inSection(run, limits.workerMs, nowMs)),
    ].map((run) => run.run_id)
  );
  const orchestratorRows = orchestrators.filter((run) => kept.has(run.run_id));
  return {
    orchestratorNeeds: orchestratorRows.filter(needsYou),
    orchestratorWorking: orchestratorRows.filter((run) => !needsYou(run)),
    workers: workers.filter((run) => kept.has(run.run_id)),
    recent: [...orchestrators, ...workers]
      .filter((run) => !kept.has(run.run_id))
      .sort((left, right) => lastActive(right) - lastActive(left))
      .slice(0, recentLimit),
  };
}

export function needsYouRuns(runs: RunSummary[]): RunSummary[] {
  return groupOrchestrators(buildOrchestratorLists(runs)).needs;
}
