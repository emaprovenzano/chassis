import { currentProjectId } from "@/services/RouteService";
import { isEmbedded, tellShell } from "@/services/RouteService";
import type { ShellMessage } from "@/globals/ts/types/DataInterfaces";
import { useSyncExternalStore } from "react";

export function usePageActive(): boolean {
  return useSyncExternalStore(subscribePageActive, isPageActive, () => true);
}

/**
 * Whether this page is worth refreshing: the browser tab is visible and, inside the shell, this
 * frame's project is the active tab. Hidden frames stay mounted (state, drafts, streams) but
 * their timers should rest; the shell's `tabs` message says which frame is in front.
 */
let tabActive = true; // outside a shell, or until the shell says otherwise
let snapshot = compute();
const listeners = new Set<() => void>();
let installed = false;

function compute(): boolean {
  return (
    tabActive &&
    (typeof document === "undefined" || document.visibilityState !== "hidden")
  );
}

function update(): void {
  const next = compute();
  if (next !== snapshot) {
    snapshot = next;
    listeners.forEach((listener) => listener());
  }
}

function install(): void {
  if (installed || typeof window === "undefined") {
    return;
  }
  installed = true;
  document.addEventListener("visibilitychange", update);
  if (isEmbedded()) {
    window.addEventListener("message", (event: MessageEvent) => {
      const data = event.data as ShellMessage | undefined;
      if (
        event.origin === window.location.origin &&
        data?.chassis &&
        data.t === "tabs"
      ) {
        tabActive = data.active !== null && data.active === currentProjectId();
        update();
      }
    });
    tellShell({ chassis: true, t: "hello" }); // the shell answers with its tabs
  }
}

export function isPageActive(): boolean {
  install();
  return snapshot;
}

export function subscribePageActive(listener: () => void): () => void {
  install();
  listeners.add(listener);
  return () => listeners.delete(listener);
}
