/**
 * One project per tab: the URL path is `/p/<id>/...` inside a project and `/` on the
 * projects home. Everything after the project id is the in-project route (`UrlStateUtils.ts`).
 */

import type { ShellMessage } from "@/globals/ts/types/DataInterfaces";
import {
  inAppWindow,
  openInAppWindow,
  openNamedWindow,
} from "./PwaWindowService";

export {
  currentProjectId,
  resetProjectId,
  splitPath,
  type SplitPath,
} from "@/utils/ProjectIdUtils";

/** Inverse of {@link splitPath}: put the project id in front of an in-project path. */
export function joinPath(projectId: string | null, path: string): string {
  if (!projectId) {
    return path;
  }
  const slash = path.startsWith("/") ? path : `/${path}`;
  return `/p/${projectId}${slash === "/" ? "" : slash}`;
}

/** Whether this page is a project tab of the shell (an iframe), not the shell itself. */
export function isEmbedded(): boolean {
  try {
    return typeof window !== "undefined" && window.self !== window.top;
  } catch {
    return true; // a cross-origin top window still means "inside a frame"
  }
}

export function tellShell(message: ShellMessage): void {
  window.parent.postMessage(message, window.location.origin);
}

/** Without a router: push the path and tell the listeners (`popstate`) the way Back would. */
export function goToPath(path: string): void {
  window.history.pushState(null, "", path);
  window.dispatchEvent(new PopStateEvent("popstate"));
}

/**
 * The router's `navigate`, bound once by `<RouterBridge>` (below the router). Navigation from
 * plain functions that are not components (`openProject`, the palette sources) goes through it,
 * so the URL stays the router's business; without a router the path is pushed to the history.
 */
type NavigateFn = (to: string, options?: { replace?: boolean }) => void;
let routerNavigate: NavigateFn | null = null;

export function bindRouterNavigate(navigate: NavigateFn | null): void {
  routerNavigate = navigate;
}

export function navigatePath(
  path: string,
  options?: { replace?: boolean }
): void {
  if (routerNavigate) {
    routerNavigate(path, options);
    return;
  }
  goToPath(path);
}

/**
 * Show a project (or Home for null) in the shell's tab strip: a frame asks its shell, the shell
 * changes its own path, which opens and activates the tab. Never a new browser tab or window.
 *
 * With no *path* the shell keeps the tab where it was (its last route): switching to a project
 * from the palette, the switcher or the phone drawer must not throw away the open session.
 */
export function openProject(projectId: string | null, path?: string): void {
  if (isEmbedded()) {
    tellShell({
      chassis: true,
      t: "open",
      id: projectId,
      ...(path === undefined ? {} : { path }),
    });
  } else {
    navigatePath(joinPath(projectId, path ?? "/"));
  }
}

let windowCount = 0;

/**
 * Whether the page runs as the installed app (`display-mode: standalone`).
 *
 * In an installed PWA a `window.open(url, '_blank')` opens a *browser tab* (a different browsing
 * context with its own chrome); a named target creates another app window instead. This is the
 * documented behaviour of in-scope `window.open` from a standalone app: the target name decides
 * whether the popup is an app window (`standalone`) or a browser tab (`_blank`).
 */
export function isStandalone(): boolean {
  try {
    return window.matchMedia?.("(display-mode: standalone)").matches ?? false;
  } catch {
    return false;
  }
}

/**
 * The explicit "Open in new window" action: a window of its own with only this project.
 *
 * In a browser tab: `_blank`, an ordinary tab. Installed (standalone): a unique target name per
 * window, so several project windows can be open at once and each stays an app window — see
 * `pwaWindow.ts` for the three attempts and why the name matters.
 */
export function openInNewWindow(projectId: string): void {
  const url = `${window.location.origin}${joinPath(projectId, "/")}?solo=1`;
  if (inAppWindow()) {
    void openInAppWindow(url).then((opened) => {
      if (!opened) {
        openInBrowserOrPwa(url, projectId);
      }
    });
    return;
  }
  openInBrowserOrPwa(url, projectId);
}

function openInBrowserOrPwa(url: string, projectId: string): void {
  if (!isStandalone()) {
    window.open(url, "_blank");
    return;
  }
  windowCount += 1;
  openNamedWindow(url, `chassis-window-${windowCount}-${projectId}`);
}
