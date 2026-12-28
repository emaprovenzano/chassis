import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import { safeStorage } from "@/utils/StorageUtils";
import { store } from "@/redux/config/store";
import { turnReadReplaced } from "@/redux/reducers/TurnReadReducer";
import { displayStatus, isRunActive } from "./RunsService";

/**
 * "Tocca a te" (your turn) read state, per window origin: `<run_id> → the stamp of the last turn
 * the user has seen`. `localStorage` is shared by the browser and the installed PWA (same origin),
 * so reading a session in one window clears it in the other.
 *
 * The stamp identifies the *turn*, not the session: a new turn end makes the old mark stale and
 * the session is your turn again. Without `ended_at` the last result sequence does the same job.
 */
const KEY = "chassis.turnRead";

export type TurnRead = Record<string, string>;

export function turnStamp(run: RunSummary): string | null {
  if (run.ended_at) {
    return run.ended_at;
  }
  if (typeof run.last_result_seq === "number") {
    return `seq:${run.last_result_seq}`;
  }
  // Nothing per-turn to key on: the session start is stable, so the mark still sticks.
  return run.started_at ?? null;
}

/**
 * The session ended its turn and waits for the user: an approval, or an idle session (the agent
 * answered and is waiting for the next message) that is still **open**. Closed sessions — done,
 * failed, or restored after a restart with no engine attached — never ask for anything: they are
 * history, not a pending turn.
 */
export function turnEnded(run: RunSummary): boolean {
  if (run.kind !== "session" || !isRunActive(run)) {
    return false;
  }
  const status = displayStatus(run);
  return status === "waiting" || status === "idle";
}

/** The session ended its turn and the user has not looked at it since. */
export function isTurnUnread(run: RunSummary, read: TurnRead): boolean {
  if (!turnEnded(run)) {
    return false;
  }
  const stamp = turnStamp(run);
  if (stamp === null) {
    return true; // waiting, with nothing to key on: show it
  }
  return read[run.run_id] !== stamp;
}

/** How many sessions of these runs are waiting for the user, unread. */
export function unreadCount(runs: RunSummary[], read: TurnRead): number {
  return runs.filter((run) => isTurnUnread(run, read)).length;
}

function load(): TurnRead {
  try {
    const parsed: unknown = JSON.parse(safeStorage()?.getItem(KEY) ?? "{}");
    if (
      parsed === null ||
      typeof parsed !== "object" ||
      Array.isArray(parsed)
    ) {
      return {};
    }
    return Object.fromEntries(
      Object.entries(parsed).filter(
        (entry): entry is [string, string] => typeof entry[1] === "string"
      )
    );
  } catch {
    return {};
  }
}

function replace(next: TurnRead): void {
  store.dispatch(turnReadReplaced(next));
}

function persist(next: TurnRead): void {
  replace(next);
  try {
    safeStorage()?.setItem(KEY, JSON.stringify(next));
  } catch {
    // Best effort: the mark lasts until the page closes.
  }
}

/** Mark the run's current turn as read (opening the session, or "Mark as read"). */
export function markTurnRead(run: RunSummary): void {
  const stamp = turnStamp(run) ?? "seen";
  const current = store.getState().turnRead.read;
  if (current[run.run_id] === stamp) {
    return;
  }
  persist({ ...current, [run.run_id]: stamp });
}

// The marks of this window start from the shared storage.
replace(load());

/** Another window read something: re-read the shared map. */
if (typeof window !== "undefined") {
  window.addEventListener("storage", (event) => {
    if (event.key === KEY) {
      replace(load());
    }
  });
}

/** Test helper: read the storage again into the store. */
export function resetTurnReadCache(): void {
  replace(load());
}
