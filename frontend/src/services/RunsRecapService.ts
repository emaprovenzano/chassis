import type { RecapGroup } from "./RunsTiersService";
import { displayStatus, isRunActive, repoLabel, runTitle } from "./RunsService";

export type RecapStatus = "all" | "needs" | "active" | "closed";

export const RECAP_STATUSES: ReadonlyArray<{ id: RecapStatus; label: string }> =
  [
    { id: "all", label: "common:general.all" },
    { id: "needs", label: "sessions:runsRecap.needsYou" },
    { id: "active", label: "sessions:runsRecap.active" },
    { id: "closed", label: "sessions:runsRecap.closed" },
  ];

/** Status bucket of an orchestrator group: waiting beats active, the rest is closed. */
export function recapBucket(group: RecapGroup): Exclude<RecapStatus, "all"> {
  if (displayStatus(group.orchestrator) === "waiting") {
    return "needs";
  }
  return isRunActive(group.orchestrator) ? "active" : "closed";
}

function matches(group: RecapGroup, query: string): boolean {
  if (!query) {
    return true;
  }
  const haystack = [group.orchestrator, ...group.subShells]
    .flatMap((run) => [runTitle(run), repoLabel(run) ?? "", run.task])
    .join("\n")
    .toLowerCase();
  return haystack.includes(query);
}

/** Groups matching the text (title, repo@branch, task of the session or its sub-shells) and the status. */
export function filterRecap(
  groups: RecapGroup[],
  query: string,
  status: RecapStatus
): RecapGroup[] {
  const needle = query.trim().toLowerCase();
  return groups.filter(
    (group) =>
      (status === "all" || recapBucket(group) === status) &&
      matches(group, needle)
  );
}

/** Counts per status chip, ignoring the status filter but honouring the text. */
export function recapCounts(
  groups: RecapGroup[],
  query: string
): Record<RecapStatus, number> {
  const counts: Record<RecapStatus, number> = {
    all: 0,
    needs: 0,
    active: 0,
    closed: 0,
  };
  for (const group of filterRecap(groups, query, "all")) {
    counts.all += 1;
    counts[recapBucket(group)] += 1;
  }
  return counts;
}
