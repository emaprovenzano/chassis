// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { MemoryFileInfo } from "@/globals/ts/types/DataInterfaces";
import { fetchMemoryFile, fetchMemoryHistory } from "@/api/MemoryApi";
import { chipLabel, factText, groupMemoryFiles } from "./MemoryGroupingService";
import MemoryPanel from "@/components/memory/memoryPanel/MemoryPanel";
import MemoryViewer from "@/components/memory/memoryViewer/MemoryViewer";

vi.mock("@/api/MemoryApi", () => ({
  fetchMemory: vi.fn(),
  fetchMemoryFile: vi.fn(),
  fetchMemoryHistory: vi.fn(),
  fetchStagingNotes: vi.fn().mockResolvedValue([]),
  fetchProposals: vi.fn().mockResolvedValue([]),
  fetchSync: vi
    .fn()
    .mockResolvedValue({ user: null, push: "manual", projects: {} }),
  fetchUserHistory: vi.fn().mockResolvedValue([]),
  fetchMemoryExternal: vi.fn().mockResolvedValue({ edits: [], refused: [] }),
  fetchUserExternal: vi.fn().mockResolvedValue({ edits: [], refused: [] }),
}));

function file(
  path: string,
  group: MemoryFileInfo["group"],
  name: string
): MemoryFileInfo {
  return {
    path,
    group,
    name,
    description: `about ${name}`,
    updated: "2026-10-20",
    aliases: [],
    size: 10,
  };
}

const FILES = [
  file("topics/providers.md", "topics", "providers"),
  file("profile.md", "profile", "profile"),
  file("MEMORY.md", "index", "index"),
  file("areas/f1.md", "areas", "f1-workbench"),
  file("topics/product.md", "topics", "product"),
  file("_inbox/x.md", "inbox", "x"),
  file("context/roadmap.md", "context", "roadmap"),
];

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("memory grouping and chips", () => {
  it("groups files in design order, sorted, without the index", () => {
    const sections = groupMemoryFiles(FILES);
    expect(sections.map((section) => section.label)).toEqual([
      "Context/",
      "Profile",
      "Topics/",
      "Areas/",
      "Inbox",
    ]);
    expect(sections[2].files.map((item) => item.name)).toEqual([
      "product",
      "providers",
    ]);
  });

  it("builds chip labels and strips markers from fact text", () => {
    expect(chipLabel({ kind: "stated" })).toBe("stated");
    expect(chipLabel({ kind: "accepted", date: "2026-10-20" })).toBe(
      "accepted 2026-10-20"
    );
    expect(chipLabel({ kind: "log", date: "2026-10-19" })).toBe(
      "log 2026-10-19"
    );
    expect(
      factText(
        "- Works on Fedora [stated] [accepted 2026-10-20] (log:2026-10-19)"
      )
    ).toBe("Works on Fedora");
  });

  it("renders the memory tab with groups and descriptions, without a history list", async () => {
    const onOpen = vi.fn();
    render(
      <MemoryPanel
        files={FILES}
        error={null}
        selectedPath={null}
        onClose={vi.fn()}
        onOpenMemory={onOpen}
      />
    );

    expect(screen.getByText("Topics/")).toBeTruthy();
    expect(screen.getByText("about providers")).toBeTruthy();
    fireEvent.click(screen.getByText("providers"));
    expect(onOpen).toHaveBeenCalledWith("topics/providers.md");
    expect(screen.queryByLabelText("Memory history")).toBeNull();
    expect(fetchMemoryHistory).not.toHaveBeenCalled();
  });

  it("renders facts with provenance chips and a raw view", async () => {
    vi.mocked(fetchMemoryFile).mockResolvedValue({
      path: "profile.md",
      frontmatter: {},
      body: "- Works on Fedora [stated]\n",
      facts: [
        {
          line: 1,
          text: "- Works on Fedora [stated]",
          tags: [{ kind: "stated" }],
        },
        {
          line: 2,
          text: "- Uses uv [accepted 2026-10-20]",
          tags: [{ kind: "accepted", date: "2026-10-20" }],
        },
      ],
    });
    render(<MemoryViewer path="profile.md" />);

    await waitFor(() =>
      expect(screen.getByText("Works on Fedora")).toBeTruthy()
    );
    expect(screen.getByText("stated")).toBeTruthy();
    expect(screen.getByText("accepted 2026-10-20")).toBeTruthy();
    // the two views say what they show, not "Facts | Raw"
    expect(
      screen.getByRole("tab", { name: "List" }).getAttribute("title")
    ).toBe("One line per fact, with where it came from");

    fireEvent.click(screen.getByRole("tab", { name: "File text" }));
    expect(screen.getByText(/Works on Fedora \[stated\]/)).toBeTruthy();
  });
});
