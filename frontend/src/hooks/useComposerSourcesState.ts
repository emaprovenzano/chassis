import { useCallback, useMemo, useRef, useState } from "react";
import { fetchFilePaths } from "@/services/FilesService";

const PATHS_REFRESH_MS = 30_000;

/** The file paths the composers offer for `@` mentions: loaded on demand, at most every 30 s. */
export function useComposerSourcesState(): {
  filePaths: string[];
  loadFiles: () => void;
} {
  const [projectPaths, setProjectPaths] = useState<string[]>([]);
  const pathsFetchedAt = useRef(0);
  const loadProjectPaths = useCallback(() => {
    if (Date.now() - pathsFetchedAt.current < PATHS_REFRESH_MS) {
      return;
    }
    pathsFetchedAt.current = Date.now();
    fetchFilePaths().then(
      (result) => setProjectPaths(result.paths),
      () => {
        pathsFetchedAt.current = 0;
      }
    );
  }, []);
  return useMemo(
    () => ({ filePaths: projectPaths, loadFiles: loadProjectPaths }),
    [projectPaths, loadProjectPaths]
  );
}
