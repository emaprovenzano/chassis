import { useEffect } from "react";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import { useAppSelector } from "@/redux/config/CustomHooks";
import {
  acquireRunsFeed,
  refreshRuns,
  upsertRun,
} from "@/services/RunsService";

export interface RunsController {
  runs: RunSummary[];
  loading: boolean;
  fetchedAt: number;
  upsertRun: (run: RunSummary) => void;
  /** Fetch immediately, e.g. after a context-menu action. */
  refresh: () => Promise<void>;
  error: string | null;
}

/**
 * The run list of this project, kept fresh by one feed per document (`RunsService`): every
 * component that reads it shares the same state and the same requests.
 *
 * The selection is not here: it lives in the URL (the router), so a reload cannot lose it.
 */
export function useRuns(): RunsController {
  const { items, loaded, fetchedAt, error } = useAppSelector(
    (state) => state.runs
  );
  useEffect(() => acquireRunsFeed(), []);
  return {
    runs: items,
    loading: !loaded,
    fetchedAt,
    upsertRun,
    refresh: refreshRuns,
    error,
  };
}
