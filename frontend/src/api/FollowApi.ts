import type { SocketFollowHandlers } from "@/globals/ts/types/DataInterfaces";
import { projectUrl } from "@/api/config/projectUrl";
import { authReady } from "./config/apiClient";

const WS_BASE_DELAY_MS = 500;
const WS_MAX_DELAY_MS = 10_000;

function websocketUrl(path: string): string {
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${protocol}//${window.location.host}${projectUrl(path)}`;
}

/**
 * Follow a WebSocket, reconnecting with exponential backoff (capped at 10 s).
 * The connection waits for the token exchange so the socket carries the auth
 * cookie. Returns a function that stops following for good.
 */
export function followSocket(
  path: string,
  handlers: SocketFollowHandlers
): () => void {
  const url = websocketUrl(path);
  let socket: WebSocket | null = null;
  let stopped = false;
  let attempt = 0;
  let retryTimer: number | undefined;

  const scheduleReconnect = () => {
    if (stopped) {
      return;
    }
    const delay = Math.min(WS_MAX_DELAY_MS, WS_BASE_DELAY_MS * 2 ** attempt);
    attempt += 1;
    retryTimer = window.setTimeout(connect, delay);
  };

  const handleMessage = (event: MessageEvent) => {
    let message: unknown;
    try {
      message = JSON.parse(String(event.data));
    } catch {
      return;
    }
    handlers.onMessage(message);
  };

  function open(): void {
    let next: WebSocket;
    try {
      next = new WebSocket(url);
    } catch {
      scheduleReconnect();
      return;
    }
    socket = next;

    next.onopen = () => {
      attempt = 0;
      handlers.onStateChange?.("open");
    };
    next.onmessage = handleMessage;
    next.onerror = () => {
      next.close();
    };
    next.onclose = () => {
      if (socket === next) {
        socket = null;
      }
      handlers.onStateChange?.("closed");
      scheduleReconnect();
    };
  }

  function connect(): void {
    if (stopped) {
      return;
    }
    handlers.onStateChange?.("connecting");
    void authReady().then(() => {
      if (stopped) {
        return;
      }
      open();
    });
  }

  connect();

  return () => {
    stopped = true;
    if (retryTimer !== undefined) {
      window.clearTimeout(retryTimer);
      retryTimer = undefined;
    }
    const current = socket;
    socket = null;
    current?.close();
  };
}
