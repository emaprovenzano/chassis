export { authReady, fetchHealth } from "./config/apiClient";

/**
 * One probe of the server, outside the shared client: no token exchange and no error thrown, only
 * what the connection watcher needs - whether the server answers and whether it refuses us.
 */
export async function probeHealth(): Promise<{
  reachable: boolean;
  denied: boolean;
}> {
  try {
    const response = await fetch("/api/health", { credentials: "include" });
    return {
      reachable: response.status !== 404,
      denied: response.status === 401,
    };
  } catch {
    return { reachable: false, denied: false };
  }
}
