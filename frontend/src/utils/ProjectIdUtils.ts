export interface SplitPath {
  /** Project id, or null on the projects home. */
  projectId: string | null;
  /** The in-project path, `/...` (with its query) as `UrlStateUtils.ts` reads and writes it. */
  path: string;
}

const PROJECT_PREFIX = /^\/p\/([A-Za-z0-9._-]+)(\/[^?]*)?(\?.*)?$/;

export function splitPath(path: string): SplitPath {
  const match = PROJECT_PREFIX.exec(path);
  if (!match) {
    return { projectId: null, path: path || "/" };
  }
  return { projectId: match[1], path: `${match[2] ?? "/"}${match[3] ?? ""}` };
}

let cached: string | null | undefined;

/** The project this tab shows; fixed when the page loads. */
export function currentProjectId(): string | null {
  if (typeof window === "undefined") {
    return null;
  }
  if (cached === undefined) {
    cached = splitPath(window.location.pathname).projectId;
  }
  return cached;
}

/** Test helper: read the project from the URL again. */
export function resetProjectId(): void {
  cached = undefined;
}
