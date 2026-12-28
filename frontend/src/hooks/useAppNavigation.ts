import { useCallback, useState } from "react";
import { useNavigate } from "react-router";
import { recordOpened } from "@/services/RecentsService";
import type { Pane } from "@/components/globals/mobileNav/MobileNav";
import {
  formatLocation,
  sameRoute,
  type UiLocation,
} from "@/utils/UrlStateUtils";

export type Go = (
  changes: Partial<UiLocation>,
  options?: { replace?: boolean }
) => void;

/**
 * Where the workbench is and how it moves. The place comes from the URL alone (`location`): every
 * change is a `navigate`, so reload, Back/Forward and shared links cannot disagree with the
 * screen. Also the phone's one-pane-at-a-time choice, and the named ways to open a screen.
 */
export function useAppNavigation(location: UiLocation) {
  const navigate = useNavigate();
  const go: Go = useCallback(
    (changes, options = {}) => {
      const next: UiLocation = { ...location, ...changes };
      const url = formatLocation(next);
      navigate(url, {
        // A different screen is a new history entry; a panel tweak only replaces the current one.
        replace: options.replace ?? sameRoute(url, formatLocation(location)),
      });
    },
    [location, navigate]
  );
  // Phones show one pane at a time. The page itself is the base: the project home opens on the
  // new-session form, not behind the sessions drawer, and a drawer opens only when the user picks
  // it. The pick belongs to the screen it was made on: a URL that names another screen (a run, a
  // file, a recap, a todo) brings the main pane back, while closing one keeps the pane the user
  // asked for (the list they came from).
  const screenKey = [
    location.runId ?? "",
    location.viewer?.kind ?? "",
    location.viewer?.path ?? "",
    location.recap ? "recap" : "",
    location.todoStart?.id ?? "",
  ].join("|");
  const [paneChoice, setPaneChoice] = useState<{ key: string; pane: Pane }>(
    () => ({
      key: screenKey,
      pane: "main",
    })
  );
  const setPane = useCallback(
    (next: Pane) => setPaneChoice({ key: screenKey, pane: next }),
    [screenKey]
  );
  const namedScreen = Boolean(
    location.runId || location.viewer || location.recap || location.todoStart
  );
  const pane: Pane =
    namedScreen && paneChoice.key !== screenKey ? "main" : paneChoice.pane;
  const openViewer = useCallback(
    (kind: "file" | "memory", path: string) => {
      recordOpened(`${kind}:${path}`);
      go({
        viewer: { kind, path },
        recap: false,
        backToRecap: false,
        todoStart: null,
      });
      setPane("main");
    },
    [go, setPane]
  );
  const closeViewer = useCallback(() => {
    go({ viewer: null });
    setPane("list");
  }, [go, setPane]);
  const openRun = useCallback(
    (runId: string | null) => {
      if (runId) {
        recordOpened(`run:${runId}`);
        go({ runId, recap: false });
        setPane("main");
      } else {
        go({ runId: null });
      }
    },
    [go, setPane]
  );

  const openOrchestrator = useCallback(
    (runId: string) => {
      recordOpened(`run:${runId}`);
      go({
        runId,
        recap: false,
        backToRecap: true,
      });
      setPane("main");
    },
    [go, setPane]
  );
  const openSubShell = useCallback(
    (runId: string) => {
      recordOpened(`run:${runId}`);
      go({
        runId,
        viewer: null,
        recap: false,
        backToRecap: true,
      });
      setPane("main");
    },
    [go, setPane]
  );
  return {
    go,
    pane,
    setPane,
    openViewer,
    closeViewer,
    openRun,
    openOrchestrator,
    openSubShell,
  };
}
