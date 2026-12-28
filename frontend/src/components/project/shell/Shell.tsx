import "./Shell.scss";
import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  useLocation,
  useNavigate,
  useNavigationType,
  useParams,
} from "react-router";
import ProjectsHome from "@/components/project/projectsHome/ProjectsHome";
import TabStrip from "@/components/project/tabStrip/TabStrip";
import { splitPath } from "@/services/RouteService";
import { joinPath } from "@/services/RouteService";
import type { ShellMessage } from "@/globals/ts/types/DataInterfaces";
import { useTabShortcuts } from "@/hooks/useTabShortcuts";
import { useProjects } from "@/hooks/useProjects";
import { tabTitle } from "@/utils/TabTitleUtils";
import { logNav } from "@/services/NavLogService";
import {
  cachedProjectName,
  rememberProjectName,
} from "@/services/ProjectNameService";
import { notifyClosedTabs } from "@/services/ProjectsService";
import {
  StopChassisDialog,
  StopOverlay,
} from "@/components/project/stopChassis/StopChassis";
import { useStopping } from "@/hooks/useStopping";
import { useStopServer } from "@/hooks/useStopServer";
import { onWindowCloseRequest } from "@/services/PwaWindowService";
import { fetchTrustItems, trustProject } from "@/services/ProjectsService";
import type { TrustItem } from "@/globals/ts/types/ResInterfaces";
import Banner from "@/components/ui/banner/Banner";
import Button from "@/components/ui/button/Button";
import ConfirmDialog from "@/components/ui/confirmDialog/ConfirmDialog";
import TrustItems from "@/components/project/trustStep/TrustItems";
import { errorText } from "@/services/ApiErrorService";
import { showErrorToast } from "@/utils/feedback/ToastUtils";

const STORE = "chassis.tabs";

/** A solo window keeps `?solo=1` on its URL, next to the route's own parameters. */
function withSolo(path: string): string {
  return `${path}${path.includes("?") ? "&" : "?"}solo=1`;
}

/** The query of the URL without `solo`, which belongs to the window, not to the route. */
function sololess(search: string): string {
  const params = new URLSearchParams(search);
  params.delete("solo");
  const rest = params.toString();
  return rest ? `?${rest}` : "";
}
const PATH_STORE = "chassis.tabPaths";

/** The in-project route of each open tab, so a reload puts every frame back where it was. */
function loadPaths(): Record<string, string> {
  try {
    const raw = JSON.parse(
      window.localStorage.getItem(PATH_STORE) ?? "{}"
    ) as unknown;
    if (raw === null || typeof raw !== "object" || Array.isArray(raw)) {
      return {};
    }
    return Object.fromEntries(
      Object.entries(raw).filter(
        (entry): entry is [string, string] =>
          typeof entry[1] === "string" && entry[1].startsWith("/")
      )
    );
  } catch {
    return {};
  }
}

function savePaths(paths: Record<string, string>): void {
  try {
    window.localStorage.setItem(PATH_STORE, JSON.stringify(paths));
  } catch {
    // No storage: the routes last until the page closes.
  }
}

function loadOpen(): string[] {
  try {
    const raw = JSON.parse(
      window.localStorage.getItem(STORE) ?? "[]"
    ) as unknown;
    return Array.isArray(raw)
      ? raw.filter((id): id is string => typeof id === "string")
      : [];
  } catch {
    return [];
  }
}

function saveOpen(ids: string[]): void {
  try {
    window.localStorage.setItem(STORE, JSON.stringify(ids));
  } catch {
    // No storage: the tabs last until the page closes.
  }
}

/**
 * The page itself: a tab strip (Home plus one tab per open project) over the panes. Each project
 * runs in its own same-origin frame, so it keeps its state while another tab is active; frames
 * are created the first time their tab is shown. The URL path is the active tab.
 */
export default function Shell({ addOpen = false }: { addOpen?: boolean } = {}) {
  const { t } = useTranslation("project");
  const solo = new URLSearchParams(window.location.search).has("solo");
  const { projects, live, totalNeedsYou, loading, refresh } = useProjects();
  const navigate = useNavigate();
  const params = useParams<{ projectId: string }>();
  const { pathname, search, key: locationKey } = useLocation();
  const navigationType = useNavigationType();
  // The URL names the project in front and its inner route: `/p/<id>/<inner>`.
  const active = params.projectId ?? null;
  const route = splitPath(pathname + sololess(search));
  const goTo = useCallback(
    (path: string, options: { fromShell?: boolean } = {}) => {
      if (options.fromShell) {
        pending.current = splitPath(path).path;
      }
      navigate(solo ? withSolo(path) : path);
    },
    [navigate, solo]
  );
  const [open, setOpen] = useState<string[]>(() => {
    const base = solo ? [] : loadOpen();
    return active && !base.includes(active) ? [...base, active] : base;
  });
  const [mounted, setMounted] = useState<string[]>(() =>
    active ? [active] : []
  );
  const stopping = useStopping();
  // The chassis window's close button opens the stop dialog here instead of a native one.
  const stopServer = useStopServer();
  const askStop = stopServer.ask;
  useEffect(() => onWindowCloseRequest(() => void askStop()), [askStop]);
  // Unread "your turn" per project, reported by its frame (read state lives in localStorage).
  const [unread, setUnread] = useState<Record<string, number>>({});
  // A tab's remembered route, from the last visit. The tab in front follows the URL; the others
  // wake up on the route they were left on, and a tab click comes back to it.
  const [paths, setPaths] = useState<Record<string, string>>(() =>
    solo ? {} : loadPaths()
  );
  // A Restricted project asks once, from the banner; the items are read when the dialog opens.
  const [trusting, setTrusting] = useState<string | null>(null);
  const [trustItems, setTrustItems] = useState<TrustItem[] | null>(null);
  async function askTrust(id: string) {
    setTrusting(id);
    setTrustItems(null);
    try {
      setTrustItems(await fetchTrustItems(id));
    } catch {
      setTrustItems([]);
    }
  }
  async function confirmTrust() {
    if (!trusting) {
      return;
    }
    try {
      await trustProject(trusting, true);
    } catch (cause) {
      // The code the server sent (i18n in errorText); the dialog closes either way.
      showErrorToast(errorText(cause, t("shell.restricted.couldNotTrust")));
    } finally {
      setTrusting(null);
      setTrustItems(null);
      refresh();
    }
  }
  const restricted = (id: string) =>
    projects.some(
      (project) =>
        project.id === id && project.available && project.trusted === false
    );
  const remember = useCallback((id: string, path: string) => {
    setPaths((current) =>
      current[id] === path ? current : { ...current, [id]: path }
    );
  }, []);
  const forget = useCallback((id: string) => {
    setPaths((current) => {
      if (!(id in current)) {
        return current;
      }
      const next = { ...current };
      delete next[id];
      return next;
    });
  }, []);
  useEffect(() => {
    if (!solo) {
      savePaths(paths);
    }
  }, [paths, solo]);
  const frames = useRef<Record<string, HTMLIFrameElement | null>>({});
  // The inner route the *shell* asked for, when it navigates by itself (a tab click, a keyboard
  // shortcut, the switcher). Only that route may be sent to a frame as a `goto`: a route the frame
  // reported must not bounce back. react-router applies a navigation in a transition, so for one
  // render the URL is still the previous one while the frame is already elsewhere — that ping-pong
  // pushed the same URL twice and broke Back.
  const pending = useRef<string | null>(null);
  // The history entry whose Back/Forward was already answered: one `goto` per entry. The frame
  // reports its own route a moment before the URL follows, and that must not look like a new Back.
  const answeredKey = useRef(locationKey);
  // The `src` each frame was created with. It never changes afterwards: a new `src` reloads the
  // whole document, so the route reaches a live frame only as a `goto` message.
  const srcs = useRef<Record<string, string>>({});
  const known = useRef<Set<string>>(new Set());
  const restored = useRef(false);

  // The URL named a project that has no tab yet (a deep link, Back, a link from Home): it gets one,
  // and a frame. Adjusted during render, the React way for state derived from the route.
  const [lastActive, setLastActive] = useState<string | null>(active);
  if (active !== lastActive) {
    setLastActive(active);
    if (active) {
      setOpen((list) => (list.includes(active) ? list : [...list, active]));
      setMounted((list) => (list.includes(active) ? list : [...list, active]));
    }
  }

  // The inner route changed (a click, a deep link, Back): the frame in front follows it.
  const wanted = route.path;
  const knownRoute = active ? paths[active] : undefined;
  useEffect(() => {
    // Back or Forward is a new request of its own: whatever the shell asked before is void.
    const fresh =
      navigationType === "POP" && answeredKey.current !== locationKey;
    if (fresh) {
      answeredKey.current = locationKey;
      pending.current = null;
    }
    if (!active) {
      return;
    }
    if (pending.current === null) {
      // Back or Forward (the only way the URL moves without the shell or the frame asking) lands
      // the frame in front on another route: it follows. A frame report is a REPLACE and a shell
      // request has `pending`, so neither comes through here.
      if (fresh && knownRoute !== undefined && knownRoute !== wanted) {
        logNav("shell", `goto from=${knownRoute} to=${wanted} (history)`);
        const frame = frames.current[active];
        if (frame?.contentWindow) {
          const message: ShellMessage = {
            chassis: true,
            t: "goto",
            path: wanted,
          };
          frame.contentWindow.postMessage(message, window.location.origin);
        }
      }
      return;
    }
    // The frame is already there: the request is settled, and must not outlive it.
    if (knownRoute === wanted) {
      pending.current = null;
      return;
    }
    if (pending.current !== wanted) {
      return;
    }
    logNav(
      "shell",
      `goto from=${knownRoute ?? "-"} to=${wanted} pending=${pending.current}`
    );
    pending.current = null;
    const frame = frames.current[active];
    if (frame?.contentWindow) {
      const message: ShellMessage = { chassis: true, t: "goto", path: wanted };
      frame.contentWindow.postMessage(message, window.location.origin);
    }
  }, [active, wanted, knownRoute, navigationType, locationKey]);

  useEffect(() => {
    if (!solo) {
      saveOpen(open);
    }
  }, [open, solo]);

  const closeTab = useCallback(
    (id: string) => {
      const at = open.indexOf(id);
      if (at < 0) {
        return;
      }
      const next = open.filter((item) => item !== id);
      setOpen(next);
      setMounted((current) => current.filter((item) => item !== id));
      delete srcs.current[id];
      forget(id);
      if (active === id) {
        const neighbour = next[at] ?? next[at - 1] ?? null;
        const target = neighbour
          ? neighbour === active
            ? route.path
            : (paths[neighbour] ?? "/")
          : "/";
        goTo(joinPath(neighbour, target), { fromShell: true });
      }
    },
    [active, forget, goTo, paths, open, route.path]
  );

  // Home removed a project: its tab, if open, closes with it.
  useEffect(() => {
    function onRemoved(event: Event) {
      const id = (event as CustomEvent<string>).detail;
      if (typeof id === "string") {
        closeTab(id);
      }
    }
    window.addEventListener("chassis:project-removed", onRemoved);
    return () =>
      window.removeEventListener("chassis:project-removed", onRemoved);
  }, [closeTab]);

  // Restored tabs of projects that were removed are dropped, with a notice.
  useEffect(() => {
    if (loading || projects.length === 0) {
      return;
    }
    const present = new Set(
      projects.filter((p) => p.available).map((p) => p.id)
    );
    const gone = open.filter(
      (id) => !present.has(id) && (!restored.current || known.current.has(id))
    );
    restored.current = true;
    projects.forEach((p) => known.current.add(p.id));
    if (gone.length > 0) {
      gone.forEach(closeTab);
      notifyClosedTabs(gone);
    }
  }, [projects, loading, open, closeTab]);

  // The names are kept so the next load can label the tabs before the list arrives.
  useEffect(() => {
    projects.forEach((p) => rememberProjectName(p.id, p.name));
  }, [projects]);

  const names = Object.fromEntries(projects.map((p) => [p.id, p.name]));
  useEffect(() => {
    document.title = tabTitle(
      active ? (names[active] ?? null) : null,
      totalNeedsYou
    );
  });

  const broadcast = useCallback(() => {
    const message: ShellMessage = { chassis: true, t: "tabs", open, active };
    Object.values(frames.current).forEach((frame) =>
      frame?.contentWindow?.postMessage(message, window.location.origin)
    );
  }, [open, active]);
  useEffect(broadcast, [broadcast]);

  useEffect(() => {
    function onMessage(event: MessageEvent) {
      const data = event.data as ShellMessage | undefined;
      if (event.origin !== window.location.origin || !data?.chassis) {
        return;
      }
      if (data.t === "open") {
        // No path in the message: the project keeps the route it was on.
        const target =
          data.path ??
          (data.id === active ? route.path : data.id ? paths[data.id] : null) ??
          "/";
        goTo(joinPath(data.id, target), { fromShell: true });
      } else if (data.t === "close") {
        closeTab(data.id);
      } else if (data.t === "path") {
        remember(data.id, data.path);
        if (data.id === active) {
          // The frame went somewhere else than the shell asked: that request is void.
          if (pending.current !== null && pending.current !== data.path) {
            pending.current = null;
          }
          // The frame reports where it went: the top URL follows it without a history entry.
          const to = joinPath(data.id, data.path);
          navigate(solo ? withSolo(to) : to, { replace: true });
        }
      } else if (data.t === "unread") {
        setUnread((current) =>
          current[data.id] === data.count
            ? current
            : { ...current, [data.id]: data.count }
        );
      } else if (data.t === "projects") {
        // A frame saved something the project list carries (its badge colour): read it again now
        // instead of waiting for the slow poll.
        refresh();
      } else if (data.t === "hello") {
        broadcast();
      } else if (data.t === "key") {
        runAction(data.action);
      }
    }
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  });

  function runAction(action: { kind: "goto"; n: number } | { kind: "close" }) {
    if (action.kind === "close") {
      if (active) {
        closeTab(active);
      }
    } else if (action.n === 1) {
      goTo("/");
    } else if (open[action.n - 2]) {
      goTo(joinPath(open[action.n - 2], paths[open[action.n - 2]] ?? "/"), {
        fromShell: true,
      });
    }
  }
  useTabShortcuts(runAction);

  function select(id: string | null) {
    const target = id === active ? route.path : id ? (paths[id] ?? "/") : "/";
    goTo(id ? joinPath(id, target) : "/", { fromShell: true });
  }

  // The server is gone: nothing below may keep probing it, so the frames go with the page.
  if (stopping.gone && stopping.state) {
    return <StopOverlay state={stopping.state} gone />;
  }

  return (
    <div className="shell">
      <TabStrip
        open={open}
        active={active}
        projects={projects}
        live={live}
        unread={unread}
        onSelect={select}
        onClose={closeTab}
        onReorder={setOpen}
        onSearch={
          active
            ? () => {
                const message: ShellMessage = { chassis: true, t: "search" };
                frames.current[active]?.contentWindow?.postMessage(
                  message,
                  window.location.origin
                );
              }
            : undefined
        }
      />
      <div className="shell__panes">
        <div className="shell__pane" hidden={active !== null}>
          <ProjectsHome key={addOpen ? "add" : "home"} addOpen={addOpen} />
        </div>
        {open
          .filter((id) => mounted.includes(id))
          .map((id) => (
            <div key={id} className="shell__project" hidden={id !== active}>
              {restricted(id) && (
                <Banner
                  variant="warn"
                  className="shell__restricted"
                  action={
                    <Button size="sm" onClick={() => void askTrust(id)}>
                      {t("shell.restricted.trust")}
                    </Button>
                  }
                >
                  {t("shell.restricted.text")}
                </Banner>
              )}
              <iframe
                ref={(node) => {
                  frames.current[id] = node;
                }}
                className="shell__frame"
                title={names[id] ?? cachedProjectName(id) ?? ""}
                hidden={id !== active}
                // Fixed at mount: the tab in front starts on the URL (a deep link, a reload), the
                // others on the route they were left on. After that, `goto` moves the frame.
                src={
                  (srcs.current[id] ??= joinPath(
                    id,
                    id === active ? route.path : (paths[id] ?? "/")
                  ))
                }
                onLoad={broadcast}
              />
            </div>
          ))}
      </div>
      {trusting && trustItems !== null && (
        <ConfirmDialog
          title={t("addProjectModal.trust.title")}
          body={<TrustItems items={trustItems} />}
          confirmLabel={t("addProjectModal.trust.trust")}
          onConfirm={() => void confirmTrust()}
          onCancel={() => {
            setTrusting(null);
            setTrustItems(null);
          }}
        />
      )}
      {stopServer.confirm && (
        <StopChassisDialog
          sessions={stopServer.confirm}
          onCancel={stopServer.cancel}
          onConfirm={() => void stopServer.stop()}
        />
      )}
      {stopping.state && <StopOverlay state={stopping.state} gone={false} />}
    </div>
  );
}
