import type { TabId, Viewer } from "@/globals/ts/types/DataInterfaces";

/** What the user is looking at, kept in the URL path so a reload restores it. */
export interface UiLocation {
  tab: TabId;
  runId: string | null;
  viewer: Viewer | null;
  recap: boolean;
  backToRecap: boolean;
  /** Init screen of a session started from a todo: the todo id, session type and model. */
  todoStart: { id: string; kind: string; model: string; effort: string } | null;
}

export const HOME_LOCATION: UiLocation = {
  tab: "sessions",
  runId: null,
  viewer: null,
  recap: false,
  backToRecap: false,
  todoStart: null,
};

const TABS: readonly TabId[] = ["sessions", "files"];
const KINDS: readonly string[] = ["reasoning", "worker"];

function encodePath(path: string): string {
  return path.split("/").map(encodeURIComponent).join("/");
}

function decodePath(path: string): string {
  try {
    return path.split("/").map(decodeURIComponent).join("/");
  } catch {
    return "";
  }
}

/** `/s/<run>`, `/file/<path>`, `/memory/<path>`, `/todo/<id>/start`, `/recap` or `/` plus `?tab=&br=`. */
export function formatLocation(location: UiLocation): string {
  let route = "/";
  if (location.viewer) {
    route = `/${location.viewer.kind}/${encodePath(location.viewer.path)}`;
  } else if (location.recap) {
    route = "/recap";
  } else if (location.todoStart && !location.runId) {
    route = `/todo/${encodeURIComponent(location.todoStart.id)}/start`;
  } else if (location.runId) {
    route = `/s/${encodeURIComponent(location.runId)}`;
  }
  const params = new URLSearchParams();
  if (location.tab !== "sessions") {
    params.set("tab", location.tab);
  }
  if (location.backToRecap) {
    params.set("br", "1");
  }
  if (location.todoStart && !location.runId) {
    params.set("ki", location.todoStart.kind);
    params.set("mo", location.todoStart.model);
    params.set("ef", location.todoStart.effort);
  }
  // A viewer (the side panel) is shown next to the chat of its run, so the run id travels as a parameter.
  if ((location.viewer || location.recap) && location.runId) {
    params.set("s", location.runId);
  }
  const query = params.toString();
  return `${route}${query ? `?${query}` : ""}`;
}

/** Inverse of {@link formatLocation}; anything unknown falls back to the home location. */
export function parseLocation(path: string): UiLocation {
  const [route = "/", query = ""] = path.split("?", 2);
  const params = new URLSearchParams(query);
  const result: UiLocation = { ...HOME_LOCATION };
  const tab = params.get("tab");
  if (tab && TABS.includes(tab as TabId)) {
    result.tab = tab as TabId;
  }
  result.backToRecap = params.get("br") === "1";
  const session = params.get("s");
  if (route.startsWith("/s/")) {
    result.runId = decodePath(route.slice(3)) || null;
  } else if (route === "/recap") {
    result.recap = true;
    result.runId = session;
  } else if (route.startsWith("/todo/") && route.endsWith("/start")) {
    const id = decodePath(route.slice("/todo/".length, -"/start".length));
    const kindParam = params.get("ki");
    const role = params.get("ro");
    const model = params.get("mo");
    const effort = params.get("ef") ?? "default";
    const kind = kindParam ?? (role === "reasoning" ? "reasoning" : "worker");
    if (id && KINDS.includes(kind) && model) {
      result.todoStart = { id, kind, model, effort };
    }
  } else if (route.startsWith("/file/") || route.startsWith("/memory/")) {
    const kind = route.startsWith("/file/") ? "file" : "memory";
    const path = decodePath(route.slice(kind.length + 2));
    if (path) {
      result.viewer = { kind, path };
      result.runId = session;
    }
  }
  return result;
}

/** Moving between places adds a history entry; panel tweaks only replace the current one. */
export function sameRoute(left: string, right: string): boolean {
  return left.split("?", 1)[0] === right.split("?", 1)[0];
}
