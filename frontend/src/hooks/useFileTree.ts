import { useCallback, useEffect, useRef, useState } from "react";
import type { RepoInfo, TreeEntry } from "@/globals/ts/types/DataInterfaces";
import type { TreeResponse } from "@/globals/ts/types/ResInterfaces";
import { fetchRepos, fetchTree } from "@/services/FilesService";
import {
  EMPTY_TREE,
  setChildren,
  toggleExpanded,
  type TreeState,
} from "@/utils/TreeUtils";
import i18n from "@/libs/lang/i18n";

const CRAWL_DEPTH = 2;

function entriesOf(tree: TreeResponse): TreeEntry[] {
  return Array.isArray(tree?.entries) ? tree.entries : [];
}

export interface FileTree {
  state: TreeState;
  repos: RepoInfo[];
  error: string | null;
  toggle: (path: string) => void;
  /** One-shot crawl of up to 2 levels, used to seed the palette. */
  crawl: () => void;
  /** Re-fetch the root and every expanded folder (after a turn, or the Files view again). */
  reload: () => Promise<void>;
  /** True while a reload is in flight (the small refresh button). */
  reloading: boolean;
}

/** Lives in App so expanded folders survive tab switches (memory only). */
export function useFileTree(): FileTree {
  const [state, setState] = useState<TreeState>(EMPTY_TREE);
  const [repos, setRepos] = useState<RepoInfo[]>([]);
  const [error, setError] = useState<string | null>(null);
  const requested = useRef(new Set<string>());
  const crawled = useRef(false);
  const [reloading, setReloading] = useState(false);

  const load = useCallback(async (path: string) => {
    if (requested.current.has(path)) {
      return;
    }
    requested.current.add(path);
    try {
      const tree = await fetchTree(path);
      setState((current) => setChildren(current, path, entriesOf(tree)));
      setError(null);
    } catch (cause) {
      requested.current.delete(path);
      setError(
        cause instanceof Error
          ? cause.message
          : i18n.t("common:loadErrors.fFiles")
      );
    }
  }, []);

  const toggle = useCallback(
    (path: string) => {
      setState((current) => toggleExpanded(current, path));
      void load(path);
    },
    [load]
  );

  const reload = useCallback(async () => {
    setReloading(true);
    const paths = ["", ...state.expanded];
    try {
      await Promise.all(
        paths.map(async (path) => {
          requested.current.delete(path);
          await load(path);
          requested.current.add(path);
        })
      );
    } finally {
      setReloading(false);
    }
  }, [load, state.expanded]);

  const crawl = useCallback(() => {
    if (crawled.current) {
      return;
    }
    crawled.current = true;
    const walk = async (path: string, depth: number) => {
      requested.current.add(path);
      try {
        const tree = await fetchTree(path);
        setState((current) => setChildren(current, path, entriesOf(tree)));
        if (depth < CRAWL_DEPTH) {
          await Promise.all(
            entriesOf(tree)
              .filter(
                (entry) =>
                  entry.type === "dir" && !requested.current.has(entry.path)
              )
              .map((entry) => walk(entry.path, depth + 1))
          );
        }
      } catch {
        requested.current.delete(path);
      }
    };
    void walk("", 0);
  }, []);

  useEffect(() => {
    requested.current.add("");
    fetchTree("").then(
      (tree) =>
        setState((current) => setChildren(current, "", entriesOf(tree))),
      (cause) => {
        requested.current.delete("");
        setError(
          cause instanceof Error ? cause.message : "Failed to load files"
        );
      }
    );
    fetchRepos().then(
      (list) => setRepos(Array.isArray(list) ? list : []),
      () => setRepos([])
    );
  }, []);

  return { state, repos, error, toggle, crawl, reload, reloading };
}
