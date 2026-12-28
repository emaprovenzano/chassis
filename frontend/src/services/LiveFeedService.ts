import { authReady } from "@/api/HealthApi";
import { openEventStream } from "@/api/EventsApi";
import { store } from "@/redux/config/store";
import { liveReceived } from "@/redux/reducers/ProjectsReducer";
import { isEmbedded } from "./RouteService";

export interface LiveCounts {
  running: number;
  needs_you: number;
  unavailable?: boolean;
  /** Digest of the project's runs: it changes when ``/runs`` would return something new. */
  runs?: string | null;
}

export interface LivePayload {
  projects: Record<string, LiveCounts>;
  user_proposals?: number;
  /** Changes when a background refresh found a new model list: the connections are read again. */
  models?: number;
  /** Changes when the CLI update check stored a new answer: the toast and Providers read again. */
  updates?: number;
}

type Listener = (payload: LivePayload) => void;

/** How far a controlled stop is: `cancelling`, `extracting` (done of total), `closing`. */
export interface StopState {
  phase: "cancelling" | "extracting" | "closing";
  done: number;
  total: number;
}

/** Whether the event stream is up. The top page owns it; frames hear it over the channel. */
export type LiveState = "connecting" | "open" | "error";

const CHANNEL = "chassis-events";
const FALLBACK_MS = 3000;

const listeners = new Set<Listener>();
const stopListeners = new Set<(state: StopState) => void>();
const stateListeners = new Set<(state: LiveState) => void>();
let state: LiveState = "connecting";
let last: LivePayload | null = null;
let source: EventSource | null = null;
let channel: BroadcastChannel | null = null;
let fallback: number | undefined;
let stopped = true;

function deliver(payload: LivePayload): void {
  last = payload;
  if (state !== "open") {
    publish("open"); // a payload is the best proof that the stream is up
  }
  store.dispatch(liveReceived(payload));
  listeners.forEach((listener) => listener(payload));
}

function publish(next: LiveState): void {
  if (next === state) {
    return;
  }
  state = next;
  stateListeners.forEach((listener) => listener(next));
  if (channel && !isEmbedded()) {
    channel.postMessage({ type: "state", state: next });
  }
}

/** The stream state, for the "backend online" indicator (no health polling while it is open). */
export function liveState(): LiveState {
  return state;
}

export function subscribeLiveState(
  listener: (state: LiveState) => void
): () => void {
  stateListeners.add(listener);
  listener(state);
  return () => {
    stateListeners.delete(listener);
  };
}

function openSource(broadcast: boolean): void {
  if (source || typeof EventSource === "undefined") {
    return;
  }
  void authReady().then(() => {
    if (stopped || source) {
      return;
    }
    source = openEventStream();
    source.onopen = () => publish("open");
    source.onerror = () => publish("error");
    source.addEventListener("stopping", (event) => {
      try {
        const state = JSON.parse((event as MessageEvent).data) as StopState;
        stopListeners.forEach((listener) => listener(state));
      } catch {
        // A broken event is skipped; the next one replaces it.
      }
    });
    source.addEventListener("projects", (event) => {
      try {
        const payload = JSON.parse((event as MessageEvent).data) as LivePayload;
        deliver(payload);
        if (broadcast) {
          channel?.postMessage({ type: "data", payload });
        }
      } catch {
        // A broken event is skipped; the next one replaces it.
      }
    });
  });
}

function start(): void {
  stopped = false;
  const embedded = isEmbedded();
  if (typeof BroadcastChannel !== "undefined") {
    channel = new BroadcastChannel(CHANNEL);
    channel.onmessage = (event: MessageEvent) => {
      const message = event.data as {
        type?: string;
        payload?: LivePayload;
        state?: LiveState;
      } | null;
      if (embedded && message?.type === "data" && message.payload) {
        deliver(message.payload);
      } else if (embedded && message?.type === "state" && message.state) {
        state = message.state;
        stateListeners.forEach((listener) =>
          listener(message.state as LiveState)
        );
      } else if (!embedded && message?.type === "request") {
        if (last) {
          channel?.postMessage({ type: "data", payload: last });
        }
        channel?.postMessage({ type: "state", state });
      }
    };
  }
  if (!embedded) {
    openSource(true); // the top page owns the one stream of the window
    return;
  }
  // A project frame listens to the shell's stream; with no answer it opens its own.
  channel?.postMessage({ type: "request" });
  fallback = window.setTimeout(() => {
    if (last === null) {
      openSource(false);
    }
  }, FALLBACK_MS);
}

function stop(): void {
  stopped = true;
  state = "connecting";
  stateListeners.forEach((listener) => listener("connecting"));
  window.clearTimeout(fallback);
  source?.close();
  source = null;
  channel?.close();
  channel = null;
  last = null;
}

/** The controlled stop in progress, pushed by the server to every connected page. */
export function subscribeStopping(
  listener: (state: StopState) => void
): () => void {
  stopListeners.add(listener);
  return () => {
    stopListeners.delete(listener);
  };
}

/**
 * The global event stream, shared with the project frames: each top page owns one `EventSource`
 * and its frames listen on a `BroadcastChannel`. A channel is per origin, not per window, so with
 * two chassis windows open every top page broadcasts and frames get each payload twice; harmless,
 * the data is global and a newer payload replaces the older.
 */
export function subscribeLive(listener: Listener): () => void {
  listeners.add(listener);
  if (listeners.size === 1) {
    start();
  } else if (last) {
    listener(last);
  }
  return () => {
    listeners.delete(listener);
    if (listeners.size === 0) {
      stop();
    }
  };
}
