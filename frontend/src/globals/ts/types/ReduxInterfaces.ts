import type { ProjectCard, RunSummary } from "@/globals/ts/types/ResInterfaces";
import type { LiveCounts } from "@/services/LiveFeedService";

/** `loaded` is false until the first successful answer: "not loaded yet" (or failed) is not "empty". */
export interface RunsState {
  items: RunSummary[];
  loaded: boolean;
  fetchedAt: number;
  error: string | null;
}

export interface ProjectsSliceState {
  items: ProjectCard[];
  loaded: boolean;
  /** Live counts from the global event stream, by project id. */
  live: Record<string, LiveCounts>;
  /** Agent proposals waiting for the user's Confirm, from the event stream. */
  userProposals: number;
}

export interface ServerState {
  /** The event stream failed and the health probe finds the server unreachable. */
  down: boolean;
  online: boolean;
  unauthorized: boolean;
}

/** `<run_id> → the stamp of the last turn the user has seen` (persisted by RunsTurnReadService). */
export interface TurnReadState {
  read: Record<string, string>;
}
