import type { ProjectCard } from "@/globals/ts/types/ResInterfaces";
import type { AddOptions } from "@/globals/ts/types/ReqInterfaces";
import type { PaletteSource } from "@/utils/PaletteUtils";
import { openProject } from "@/services/RouteService";
import type { LiveCounts } from "@/services/LiveFeedService";
import i18n from "@/libs/lang/i18n";
import { addProject as postProject, fetchProjects } from "@/api/ProjectsApi";
import {
  acceptProjectChecks,
  fetchTrustItems,
  setProjectTrust,
} from "@/api/ProjectsApi";
import { authReady } from "@/api/HealthApi";
import { isPageActive, subscribePageActive } from "@/hooks/usePageActive";
import { store } from "@/redux/config/store";
import { projectsReceived } from "@/redux/reducers/ProjectsReducer";
import { isEmbedded } from "@/services/RouteService";
import { subscribeLive } from "@/services/LiveFeedService";
import { statusOf } from "@/services/ApiErrorService";
import { showWarnToast } from "@/utils/feedback/ToastUtils";
export {
  chooseFolder,
  fetchAppSettings,
  fetchSuggestions,
  folderDialogAvailable,
  importMemory,
  locateProject,
  planInit,
  putAppSettings,
  removeProject,
} from "@/api/ProjectsApi";

/** The folder is not a git repo and holds none: the server answers 409 and `newRepo` is the way on. */
export function isNotARepo(cause: unknown): boolean {
  return statusOf(cause) === 409;
}

/** The "Projects" palette source: choosing one opens it in its own tab, like the switcher. */
export function buildProjectSource(
  projects: ProjectCard[],
  live: Record<string, LiveCounts>,
  current: string | null
): PaletteSource {
  return {
    id: "projects",
    label: i18n.t("project:shared.projects"),
    items: projects
      .filter((project) => project.available && project.id !== current)
      .map((project) => {
        const waiting = live[project.id]?.needs_you ?? project.needs_you ?? 0;
        return {
          id: project.id,
          title: project.name,
          subtitle:
            waiting > 0
              ? `${project.path} · ${i18n.t("project:shared.needYou", { n: waiting })}`
              : project.path,
          searchText: `${project.name} ${project.path}`,
          onOpen: () => openProject(project.id),
        };
      }),
  };
}

// The event stream carries the live counts; the project list itself (names, paths, availability)
// changes when a project is added or removed, so only the shell polls it, and slowly.
const REFRESH_MS = 120_000;

let loading: Promise<void> | null = null;

/** Fetch the project list now; a call during a fetch shares it. */
export function refreshProjects(): Promise<void> {
  loading ??= authReady()
    .then(fetchProjects)
    .then(
      (list) => {
        store.dispatch(projectsReceived(Array.isArray(list) ? list : []));
      },
      () => undefined // not loaded: the next poll tries again
    )
    .finally(() => {
      loading = null;
    });
  return loading;
}

/** One registered project's card, fetched fresh; undefined when the list does not hold it. */
export async function findProject(
  id: string
): Promise<ProjectCard | undefined> {
  return (await fetchProjects()).find((item) => item.id === id);
}

/**
 * Add a project and refresh the list at once, so the Home shows it without waiting for the poll
 * A failed add leaves the list as it was.
 */
export async function addProject(
  path: string,
  options: AddOptions = {}
): Promise<ProjectCard> {
  const card = await postProject(path, options);
  await refreshProjects();
  return card;
}

/** Trusted or Restricted: the card comes back and the list is re-read. */
export async function trustProject(
  id: string,
  trusted: boolean
): Promise<ProjectCard> {
  const card = await setProjectTrust(id, trusted);
  await refreshProjects();
  return card;
}

/** The checks as they are now are accepted; nothing else changes. */
export function acceptProjectChecksNow(id: string): Promise<ProjectCard> {
  return acceptProjectChecks(id);
}

export { fetchTrustItems };

function startProjectsFeed(): () => void {
  let timer: number | undefined;
  const embedded = isEmbedded();
  const apply = () => {
    window.clearInterval(timer);
    timer = undefined;
    if (!isPageActive()) {
      return;
    }
    void refreshProjects();
    // A project frame loads the list when it comes in front and then keeps it: the shell owns
    // the polling, so three open tabs do not mean three pollers.
    if (!embedded) {
      timer = window.setInterval(() => void refreshProjects(), REFRESH_MS);
    }
  };
  apply();
  const unsubscribeActive = subscribePageActive(apply);
  // The live counts reach the store through LiveFeedService; subscribing keeps the stream open.
  const unsubscribeLive = subscribeLive(() => undefined);
  return () => {
    window.clearInterval(timer);
    unsubscribeActive();
    unsubscribeLive();
  };
}

let feedUsers = 0;
let stopFeed: (() => void) | null = null;

/** One feed per document, shared by every component that reads the projects; the last release stops it. */
export function acquireProjectsFeed(): () => void {
  feedUsers += 1;
  if (feedUsers === 1) {
    stopFeed = startProjectsFeed();
  }
  return () => {
    feedUsers -= 1;
    if (feedUsers === 0) {
      stopFeed?.();
      stopFeed = null;
    }
  };
}

/** Restored tabs of projects that are gone were dropped: say which. */
export function notifyClosedTabs(names: string[]): void {
  showWarnToast(
    i18n.t("project:shell.closedTabsOfProjects", { names: names.join(", ") })
  );
}
