import { useEffect } from "react";
import { isEmbedded, tellShell } from "@/services/RouteService";
import type { TabAction } from "@/globals/ts/types/DataInterfaces";
import { tabAction } from "@/utils/TabShortcutsUtils";

/** In the shell the action runs here; in a project frame it is sent up to the shell. */
export function useTabShortcuts(onAction?: (action: TabAction) => void): void {
  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      const action = tabAction(event);
      if (!action) {
        return;
      }
      event.preventDefault();
      if (isEmbedded()) {
        tellShell({ chassis: true, t: "key", action });
      } else {
        onAction?.(action);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onAction]);
}
