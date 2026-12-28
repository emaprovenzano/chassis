import { describe, expect, it } from "vitest";
import type { TreeEntry } from "@/globals/ts/types/DataInterfaces";
import {
  EMPTY_TREE,
  knownFilePaths,
  repoOfFile,
  repoFor,
  setChildren,
  toggleExpanded,
  visibleRows,
} from "./TreeUtils";

function entry(path: string, type: "dir" | "file"): TreeEntry {
  return { name: path.split("/").at(-1) ?? path, path, type, mtime: 0 };
}

describe("file tree state", () => {
  const root = [entry("demo-api", "dir"), entry("CLAUDE.md", "file")];
  const be = [
    entry("demo-api/src", "dir"),
    entry("demo-api/README.md", "file"),
  ];

  it("shows only the loaded level until a folder is expanded", () => {
    const state = setChildren(EMPTY_TREE, "", root);
    expect(visibleRows(state).map((row) => row.entry.path)).toEqual([
      "demo-api",
      "CLAUDE.md",
    ]);
  });

  it("marks an expanded folder as loading until its children arrive", () => {
    const state = toggleExpanded(setChildren(EMPTY_TREE, "", root), "demo-api");
    expect(visibleRows(state)[0]).toMatchObject({ open: true, loading: true });
  });

  it("lists children nested under an expanded folder and collapses again", () => {
    let state = setChildren(EMPTY_TREE, "", root);
    state = setChildren(toggleExpanded(state, "demo-api"), "demo-api", be);
    const rows = visibleRows(state);
    expect(rows.map((row) => [row.entry.path, row.depth])).toEqual([
      ["demo-api", 0],
      ["demo-api/src", 1],
      ["demo-api/README.md", 1],
      ["CLAUDE.md", 0],
    ]);

    state = toggleExpanded(state, "demo-api");
    expect(visibleRows(state)).toHaveLength(2);
    // children stay cached, so re-expanding needs no new load
    expect(visibleRows(toggleExpanded(state, "demo-api"))).toHaveLength(4);
  });

  it("finds repo info for a root folder and collects known file paths", () => {
    const repos = [
      {
        path: "demo-api",
        branch: "main",
        default_branch: "main",
        dirty: true,
      },
    ];
    expect(repoFor(root[0], repos)?.branch).toBe("main");
    expect(repoFor(root[1], repos)).toBeUndefined();
    expect(knownFilePaths({ "": root, "demo-api": be })).toEqual([
      "CLAUDE.md",
      "demo-api/README.md",
    ]);
  });

  it("finds the repo of a file by the longest path prefix", () => {
    const repos = [
      {
        path: "demo-api",
        branch: "main",
        default_branch: "main",
        dirty: false,
      },
      {
        path: "demo-api/vendor",
        branch: "v1",
        default_branch: "v1",
        dirty: true,
      },
    ];
    expect(repoOfFile("demo-api/src/a.py", repos)?.branch).toBe("main");
    expect(repoOfFile("demo-api/vendor/x.c", repos)?.branch).toBe("v1");
    expect(repoOfFile("chassis-bear/a.py", repos)).toBeUndefined();
    expect(repoOfFile("CLAUDE.md", repos)).toBeUndefined();
  });
});
