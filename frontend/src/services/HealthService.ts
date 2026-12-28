import { probeHealth } from "@/api/HealthApi";
import { store } from "@/redux/config/store";
import { serverChanged } from "@/redux/reducers/ServerReducer";
import { subscribeLiveState, type LiveState } from "./LiveFeedService";
export { authReady, fetchHealth, probeHealth } from "@/api/HealthApi";

const OFFLINE_POLL_MS = 1500;
const FALLBACK_POLL_MS = 3000;

const reconnectListeners = new Set<() => void>();

/** The server answers again after being down: tell whoever asked, once. */
function markUp(patch: { unauthorized?: boolean }): void {
  const wasDown = store.getState().server.down;
  store.dispatch(serverChanged({ ...patch, online: true, down: false }));
  if (wasDown) {
    reconnectListeners.forEach((listener) => listener());
  }
}

/**
 * Track whether the server answers. The shared event stream is the source of truth: while it is
 * open the backend is up and **no request is sent** (`/api/health` polls cost 20 requests a minute
 * per frame and told us nothing more). When the stream errors, a health probe runs every 1.5 s
 * until the server answers again, which also tells "down" from "not logged in" (401). A page whose
 * build has no `EventSource` (tests) keeps the old probe.
 */
function startServerWatch(): () => void {
  let timer: number | undefined;
  /** Bumped by every stream change and by the stop: a probe that started before it is dropped. */
  let generation = 0;

  async function check() {
    const mine = generation;
    const { reachable, denied } = await probeHealth();
    if (mine !== generation) {
      return;
    }
    if (reachable) {
      markUp({ unauthorized: denied });
    } else {
      store.dispatch(
        serverChanged({ unauthorized: denied, online: false, down: true })
      );
    }
    timer = window.setTimeout(
      () => void check(),
      reachable ? FALLBACK_POLL_MS : OFFLINE_POLL_MS
    );
  }

  const unsubscribe = subscribeLiveState((stream: LiveState) => {
    generation += 1;
    window.clearTimeout(timer);
    if (stream === "open") {
      markUp({ unauthorized: false });
      return;
    }
    store.dispatch(serverChanged({ online: false }));
    const hasStream = typeof EventSource !== "undefined";
    if (hasStream && stream !== "error") {
      return; // connecting: the stream answers within a tick
    }
    // The stream failed: probe at once. Without a stream (no EventSource) keep the old cadence,
    // so a page never probes on load when there is nothing to fix.
    timer = window.setTimeout(
      () => void check(),
      hasStream ? 0 : FALLBACK_POLL_MS
    );
  });

  return () => {
    generation += 1;
    window.clearTimeout(timer);
    unsubscribe();
  };
}

let watchUsers = 0;
let stopWatch: (() => void) | null = null;

/** One watcher per document; `onReconnect` runs each time the server comes back after being down. */
export function acquireServerWatch(onReconnect: () => void): () => void {
  reconnectListeners.add(onReconnect);
  watchUsers += 1;
  if (watchUsers === 1) {
    stopWatch = startServerWatch();
  }
  return () => {
    reconnectListeners.delete(onReconnect);
    watchUsers -= 1;
    if (watchUsers === 0) {
      stopWatch?.();
      stopWatch = null;
    }
  };
}
