// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { TreeEntry } from "@/globals/ts/types/DataInterfaces";
import { fetchFileContent } from "@/api/FilesApi";
import QuickPalette from "@/components/search/quickPalette/QuickPalette";
import { buildFileSource, buildMemorySource } from "@/utils/SourcesUtils";
import FileViewer from "@/components/files/fileViewer/FileViewer";
import FilesPanel from "./FilesPanel";
import { EMPTY_TREE, setChildren, toggleExpanded } from "@/utils/TreeUtils";
import type { FileTree } from "@/hooks/useFileTree";

/** The side panel's header slot, where the Edit button goes. */
function slot(): HTMLElement {
  return document.body.appendChild(document.createElement("div"));
}

vi.mock("@/api/FilesApi", () => ({
  fetchTree: vi.fn(),
  fetchRepos: vi.fn(),
  fetchFileContent: vi.fn(),
}));

const root: TreeEntry[] = [
  { name: "demo-api", path: "demo-api", type: "dir", mtime: 0 },
  { name: "CLAUDE.md", path: "CLAUDE.md", type: "file", size: 5, mtime: 0 },
];

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("FilesPanel", () => {
  it("shows repo branch badge and dirty dot, toggles folders and opens files", () => {
    const toggle = vi.fn();
    const onOpenFile = vi.fn();
    const tree: FileTree = {
      state: setChildren(EMPTY_TREE, "", root),
      repos: [
        {
          path: "demo-api",
          branch: "feat/x",
          default_branch: "main",
          dirty: true,
        },
      ],
      error: null,
      toggle,
      crawl: vi.fn(),
      reload: vi.fn().mockResolvedValue(undefined),
      reloading: false,
    };
    render(
      <FilesPanel tree={tree} selectedPath={null} onOpenFile={onOpenFile} />
    );

    expect(screen.getByText("feat/x")).toBeTruthy();
    expect(screen.getByRole("img", { name: "Dirty" })).toBeTruthy();
    fireEvent.click(screen.getByText("demo-api"));
    expect(toggle).toHaveBeenCalledWith("demo-api");
    fireEvent.click(screen.getByText("CLAUDE.md"));
    expect(onOpenFile).toHaveBeenCalledWith("CLAUDE.md");
  });

  it("marks an expanded folder as expanded", () => {
    const tree: FileTree = {
      state: toggleExpanded(setChildren(EMPTY_TREE, "", root), "demo-api"),
      repos: [],
      error: null,
      reload: vi.fn().mockResolvedValue(undefined),
      reloading: false,
      toggle: vi.fn(),
      crawl: vi.fn(),
    };
    render(<FilesPanel tree={tree} selectedPath={null} onOpenFile={vi.fn()} />);
    expect(
      screen
        .getByRole("treeitem", { name: /demo-api/ })
        .getAttribute("aria-expanded")
    ).toBe("true");
  });
});

describe("FileViewer", () => {
  it("shows path, size, line numbers and a truncation notice", async () => {
    vi.mocked(fetchFileContent).mockResolvedValue({
      path: "a.txt",
      size: 2048,
      mtime: 0,
      encoding: "utf-8",
      text: "one\ntwo\n",
      truncated: true,
      sha256: "x",
    });
    render(<FileViewer path="a.txt" actions={slot()} />);
    await waitFor(() => expect(screen.getByText("two")).toBeTruthy());
    expect(screen.getByText("2.0 KB", { exact: false })).toBeTruthy();
    expect(screen.getByText("2")).toBeTruthy();
    expect(screen.getByText(/truncated/)).toBeTruthy();
  });

  it("shows binary files as such", async () => {
    vi.mocked(fetchFileContent).mockResolvedValue({
      path: "b.bin",
      size: 3,
      mtime: 0,
      encoding: "binary",
      truncated: false,
      sha256: "x",
    });
    render(<FileViewer path="b.bin" actions={slot()} />);
    await waitFor(() => expect(screen.getByText("Binary file")).toBeTruthy());
  });
});

describe("palette with file and memory sources", () => {
  it("finds a file and a memory file by name and opens them", async () => {
    const openFile = vi.fn();
    const openMemory = vi.fn();
    const sources = [
      buildFileSource(["demo-api/src/app.py"], openFile),
      buildMemorySource(
        [
          {
            path: "topics/providers.md",
            group: "topics",
            name: "providers",
            description: "Providers and plans",
            updated: "2026-10-20",
            aliases: [],
            size: 1,
          },
        ],
        openMemory
      ),
    ];
    render(
      <QuickPalette
        runs={[]}
        extraSources={sources}
        onOpenRun={vi.fn()}
        onClose={vi.fn()}
      />
    );
    const input = screen.getByRole("combobox");

    fireEvent.change(input, { target: { value: "app.py" } });
    await screen.findByRole("option", { name: /app\.py/ });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(openFile).toHaveBeenCalledWith("demo-api/src/app.py");

    fireEvent.change(input, { target: { value: "plans" } });
    expect(await screen.findByText("Memory")).toBeTruthy();
    fireEvent.keyDown(input, { key: "Enter" });
    expect(openMemory).toHaveBeenCalledWith("topics/providers.md");
  });
});
