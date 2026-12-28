import type { RepoInfo, TreeEntry } from "@/globals/ts/types/DataInterfaces";

/** Expanded-folder paths and loaded levels; kept in memory for the session. */
export interface TreeState {
  expanded: ReadonlySet<string>;
  children: Readonly<Record<string, TreeEntry[]>>;
}

export const EMPTY_TREE: TreeState = { expanded: new Set(), children: {} };

export interface TreeRow {
  entry: TreeEntry;
  depth: number;
  open: boolean;
  loading: boolean;
}

export function toggleExpanded(state: TreeState, path: string): TreeState {
  const expanded = new Set(state.expanded);
  if (!expanded.delete(path)) {
    expanded.add(path);
  }
  return { ...state, expanded };
}

export function setChildren(
  state: TreeState,
  path: string,
  entries: TreeEntry[]
): TreeState {
  return { ...state, children: { ...state.children, [path]: entries } };
}

/** Flatten the visible part of the tree; open folders without loaded children are `loading`. */
export function visibleRows(state: TreeState, root = ""): TreeRow[] {
  const rows: TreeRow[] = [];
  const walk = (parent: string, depth: number) => {
    for (const entry of state.children[parent] ?? []) {
      const open = entry.type === "dir" && state.expanded.has(entry.path);
      rows.push({
        entry,
        depth,
        open,
        loading: open && state.children[entry.path] === undefined,
      });
      if (open) {
        walk(entry.path, depth + 1);
      }
    }
  };
  walk(root, 0);
  return rows;
}

export function repoFor(
  entry: TreeEntry,
  repos: RepoInfo[]
): RepoInfo | undefined {
  return repos.find((repo) => repo.path === entry.path);
}

/** Every file path known from the loaded levels (palette source). */
export function knownFilePaths(
  children: Readonly<Record<string, TreeEntry[]>>
): string[] {
  const paths = new Set<string>();
  for (const entries of Object.values(children)) {
    for (const entry of entries) {
      if (entry.type === "file") {
        paths.add(entry.path);
      }
    }
  }
  return [...paths].sort();
}

export function formatSize(bytes: number): string {
  if (bytes < 1024) {
    return `${bytes} B`;
  }
  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`;
  }
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function formatMtime(mtime: number | string): string {
  const date =
    typeof mtime === "number" ? new Date(mtime * 1000) : new Date(mtime);
  return Number.isNaN(date.getTime())
    ? String(mtime)
    : date.toISOString().slice(0, 16).replace("T", " ");
}

/** Repo that contains the file: the one whose path is the longest prefix of the file path. */
export function repoOfFile(
  path: string,
  repos: RepoInfo[]
): RepoInfo | undefined {
  return repos
    .filter((repo) => path === repo.path || path.startsWith(`${repo.path}/`))
    .sort((left, right) => right.path.length - left.path.length)[0];
}
