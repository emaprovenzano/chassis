import { useEffect, useMemo } from "react";
import type { ProjectCard } from "@/globals/ts/types/ResInterfaces";
import { useAppSelector } from "@/redux/config/CustomHooks";
import type { LiveCounts } from "@/services/LiveFeedService";
import {
  acquireProjectsFeed,
  refreshProjects,
} from "@/services/ProjectsService";

export type { LiveCounts };

export interface ProjectsState {
  projects: ProjectCard[];
  /** Live counts from the global event stream, by project id. */
  live: Record<string, LiveCounts>;
  /** Sessions waiting for the user, over every project. */
  totalNeedsYou: number;
  /** Agent proposals waiting for the user's Confirm, from the event stream. */
  userProposals: number;
  loading: boolean;
  refresh: () => void;
}

/** The registered projects, refreshed on a slow timer while the page is in front and live through `/api/events`. */
export function useProjects(): ProjectsState {
  const { items, loaded, live, userProposals } = useAppSelector(
    (state) => state.projects
  );
  useEffect(() => acquireProjectsFeed(), []);

  const totalNeedsYou = useMemo(
    () =>
      Object.values(live).reduce((sum, item) => sum + (item.needs_you ?? 0), 0),
    [live]
  );
  return {
    projects: items,
    live,
    totalNeedsYou,
    userProposals,
    loading: !loaded,
    refresh: () => void refreshProjects(),
  };
}
