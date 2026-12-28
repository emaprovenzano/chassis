import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import { safeStorage } from "@/utils/StorageUtils";

const STORAGE_KEY = "chassis.lastSeenSeq";

export type SeenMap = Record<string, number>;

export function loadSeen(storage: Storage | null = safeStorage()): SeenMap {
  try {
    const parsed: unknown = JSON.parse(storage?.getItem(STORAGE_KEY) ?? "{}");
    if (parsed === null || typeof parsed !== "object") {
      return {};
    }
    const seen: SeenMap = {};
    for (const [key, value] of Object.entries(parsed)) {
      if (typeof value === "number") {
        seen[key] = value;
      }
    }
    return seen;
  } catch {
    return {};
  }
}

let current: SeenMap | null = null;

function snapshot(): SeenMap {
  current ??= loadSeen();
  return current;
}

function store(next: SeenMap): void {
  current = next;
  try {
    safeStorage()?.setItem(STORAGE_KEY, JSON.stringify(next));
  } catch {
    // Best effort: the counter just resets on reload.
  }
}

/** Remember the newest result seq the user has seen for a run (never goes backwards). */
export function markSeen(runId: string, seq: number): void {
  const seen = snapshot();
  if ((seen[runId] ?? -Infinity) >= seq) {
    return;
  }
  store({ ...seen, [runId]: seq });
}

/** Test helper: drop the in-memory copy so storage is re-read. */
export function resetSeenCache(): void {
  current = null;
}

export function isUnread(run: RunSummary, seen: SeenMap): boolean {
  if (typeof run.last_result_seq !== "number") {
    return false;
  }
  return run.last_result_seq > (seen[run.run_id] ?? -1);
}
