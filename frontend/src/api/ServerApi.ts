import { apiGet, apiPost } from "./config/apiClient";

/** A session in a turn: what a stop would close forcibly. */
export interface WorkingSession {
  id: string;
  title: string;
  project: string;
}

/**
 * Ask the backend for the controlled stop (the one path of the CLI, the window and the UI).
 * The caller has already asked the user, so the stop is forced: running turns are cancelled,
 * the memory is extracted, then the server exits.
 */
export function shutdownServer(): Promise<{ status: string }> {
  return apiPost<{ status: string }>("/api/server/shutdown?force=true");
}

/** The sessions in a turn, to name them in the confirmation. */
export function fetchWorkingSessions(): Promise<{
  sessions: WorkingSession[];
  /** The folder with chassis's data and `server.log`. */
  state_dir?: string;
}> {
  return apiGet<{ sessions: WorkingSession[]; state_dir?: string }>(
    "/api/server/working"
  );
}
