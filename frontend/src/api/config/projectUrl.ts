import { currentProjectId } from "@/utils/ProjectIdUtils";

/** Routes served by the server itself, not by a project. */
const GLOBAL_API = [
  "/api/projects",
  "/api/events",
  "/api/me",
  "/api/connections",
  "/api/harnesses",
  "/api/health",
  "/api/app-settings",
  "/api/user-memory",
  "/api/memory-sync",
  "/api/memory-backup",
  "/api/server",
  "/api/folder-dialog",
  "/api/editors",
];

/** `/api/x` becomes `/api/p/<id>/x` (and `/ws/x` `/ws/p/<id>/x`) inside a project tab. */
export function projectUrl(path: string): string {
  const id = currentProjectId();
  const global = GLOBAL_API.some(
    (prefix) =>
      path === prefix ||
      (path.startsWith(prefix) && /^[/?]/.test(path.slice(prefix.length)))
  );
  // A path already aimed at a project (`/api/p/<id>/…`, used to read another project) stays as it is.
  if (!id || global || path.startsWith("/api/p/")) {
    return path;
  }
  const match = /^\/(api|ws)(\/.*)$/.exec(path);
  return match ? `/${match[1]}/p/${id}${match[2]}` : path;
}
