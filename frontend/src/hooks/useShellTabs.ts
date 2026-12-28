import { useEffect, useState } from "react";
import { isEmbedded, tellShell } from "@/services/RouteService";
import type { ShellMessage } from "@/globals/ts/types/DataInterfaces";

export interface ShellTabs {
  /** Ids of the projects open as tabs in the shell; empty when not inside a shell. */
  open: string[];
  active: string | null;
}

const NONE: ShellTabs = { open: [], active: null };

/** What the shell says about its tabs; a project frame uses it to list them in the drawer. */
export function useShellTabs(): ShellTabs {
  const [tabs, setTabs] = useState<ShellTabs>(NONE);
  useEffect(() => {
    if (!isEmbedded()) {
      return;
    }
    function onMessage(event: MessageEvent) {
      const data = event.data as ShellMessage | undefined;
      if (
        event.origin === window.location.origin &&
        data?.chassis &&
        data.t === "tabs"
      ) {
        setTabs({ open: data.open, active: data.active });
      }
    }
    window.addEventListener("message", onMessage);
    tellShell({ chassis: true, t: "hello" }); // the shell answers with its tabs
    return () => window.removeEventListener("message", onMessage);
  }, []);
  return tabs;
}
