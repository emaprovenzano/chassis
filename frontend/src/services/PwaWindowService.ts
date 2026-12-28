/**
 * "Open in new window" for the installed app (item 8).
 *
 * In a browser tab `_blank` is right. In an installed PWA the same call can open a *browser tab*
 * instead of another app window; the documented way to get an app window is a named target, and
 * the three attempts below are the ones that can do it, in the order that worked for other apps:
 *
 *  1. `window.open(url, name, 'popup')` — a popup window with a name;
 *  2. `window.open(url, name)` — a named window, no features (some Chromium versions treat the
 *     features string as “open a tab”);
 *  3. a synthetic click on `<a target=name>` — the fallback when the popup blocker eats both.
 *
 * The first call that returns a window wins. Nothing here can tell an app window from a tab from
 * the page's side, so the app relies on the manual check in the notes.
 */

/**
 * The chassis window (pywebview) hands the page `window.pywebview.api`; `window.open` there
 * goes to the system browser, so a second window is asked of the host process instead.
 */
export interface AppWindowApi {
  open_window?: (url: string) => Promise<boolean>;
}

function appWindowApi(): AppWindowApi | undefined {
  return (window as unknown as { pywebview?: { api?: AppWindowApi } }).pywebview
    ?.api;
}

/** Whether the page runs in the chassis window; synchronous, so a browser tab keeps its gesture. */
export function inAppWindow(): boolean {
  return typeof appWindowApi()?.open_window === "function";
}

/** Ask the chassis window for another window; false when not inside it (or it refused). */
export async function openInAppWindow(
  url: string,
  api: AppWindowApi | undefined = appWindowApi()
): Promise<boolean> {
  if (typeof api?.open_window !== "function") {
    return false;
  }
  try {
    return (await api.open_window(url)) === true;
  } catch {
    return false;
  }
}

export type OpenFn = (
  url: string,
  target: string,
  features?: string
) => Window | null;
export type ClickFn = (url: string, target: string) => void;

export type PwaAttempt = "popup" | "named" | "anchor";

export interface OpenDeps {
  open?: OpenFn;
  click?: ClickFn;
}

export function clickAnchor(url: string, target: string): void {
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.target = target;
  anchor.rel = "noopener";
  anchor.style.display = "none";
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
}

/** Try the three ways; returns the attempt that produced a window, or null. */
export function openNamedWindow(
  url: string,
  name: string,
  deps: OpenDeps = {}
): PwaAttempt | null {
  const open =
    deps.open ?? ((...args: Parameters<OpenFn>) => window.open(...args));
  const click = deps.click ?? clickAnchor;

  if (open(url, name, "popup")) {
    return "popup";
  }
  if (open(url, name)) {
    return "named";
  }
  click(url, name);
  return "anchor";
}

/**
 * The chassis window asks the page to open the stop dialog when it is closed (appwindow.py,
 * `CloseGuard`): it calls this global and takes `true` as "the page is alive and shows it".
 * The name is the one in `appwindow.CLOSE_REQUEST_JS`.
 */
const CLOSE_REQUEST_HOOK = "chassisCloseRequest";

/** Answer the window's close request with `handler`; returns the cleanup. */
export function onWindowCloseRequest(handler: () => void): () => void {
  const host = window as unknown as Record<string, unknown>;
  host[CLOSE_REQUEST_HOOK] = () => {
    handler();
    return true;
  };
  return () => {
    delete host[CLOSE_REQUEST_HOOK];
  };
}
