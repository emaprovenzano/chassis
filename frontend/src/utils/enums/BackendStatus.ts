/** Backend reachability, shown as a dot in the right rail and in the phone top bar. */

export type BackendStatus = "loading" | "online" | "offline";

export const STATUS_LABELS: Record<BackendStatus, string> = {
  loading: "globals:backendStatus.connectingToBackend",
  online: "globals:backendStatus.backendOnline",
  offline: "globals:backendStatus.backendOffline",
};
