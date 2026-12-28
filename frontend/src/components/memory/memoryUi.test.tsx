// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/api/config/apiClient";
import { showErrorToast, showSuccessToast } from "@/utils/feedback/ToastUtils";
import type {
  MemoryCommit,
  MemoryNote,
} from "@/globals/ts/types/DataInterfaces";
import {
  applySessionNotes,
  applyStagingNote,
  fetchMemoryHistory,
  fetchMemorySpecs,
  fetchStagingNotes,
  rejectStagingNote,
  undoMemoryCommit,
} from "@/api/MemoryApi";
import MemoryPanel, {
  VIEW_STORAGE_KEY,
} from "@/components/memory/memoryPanel/MemoryPanel";

vi.mock("@/utils/feedback/ToastUtils", () => ({
  showErrorToast: vi.fn(),
  showWarnToast: vi.fn(),
  showSuccessToast: vi.fn(),
}));

vi.mock("@/api/MemoryApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/api/MemoryApi")>()),
  fetchMemory: vi.fn(),
  fetchMemoryFile: vi.fn(),
  fetchMemoryHistory: vi.fn(),
  fetchMemorySpecs: vi.fn(),
  fetchStagingNotes: vi.fn(),
  applyStagingNote: vi.fn().mockResolvedValue({}),
  rejectStagingNote: vi.fn().mockResolvedValue({}),
  applySessionNotes: vi.fn().mockResolvedValue({ applied: [], failed: [] }),
  undoMemoryCommit: vi.fn(),
  fetchProposals: vi.fn().mockResolvedValue([]),
  fetchSync: vi.fn().mockResolvedValue({
    user: null,
    push: "manual",
    backup: "",
    projects: {},
  }),
  fetchUserHistory: vi.fn().mockResolvedValue([]),
}));

const NOW = Date.now();
const ago = (ms: number) => new Date(NOW - ms).toISOString();

function commit(
  overrides: Partial<MemoryCommit> & Pick<MemoryCommit, "sha">
): MemoryCommit {
  return {
    date: ago(5 * 60_000),
    subject: `memory: change ${overrides.sha}`,
    files: ["memory/profile.md"],
    undoable: false,
    reverted_by: null,
    notes: [],
    ...overrides,
  };
}

function note(id: number, overrides: Partial<MemoryNote> = {}): MemoryNote {
  return {
    id,
    created_at: ago(2 * 3600_000),
    session_id: null,
    source: "orchestrator",
    kind: "remember",
    text: `note text ${id}`,
    target: "profile.md",
    status: "pending",
    reason: null,
    commit_sha: null,
    flushed_at: null,
    ...overrides,
  };
}

function renderPanel() {
  const onRefresh = vi.fn();
  const onOpen = vi.fn();
  render(
    <MemoryPanel
      files={[]}
      error={null}
      selectedPath={null}
      onClose={vi.fn()}
      onOpenMemory={onOpen}
      onRefresh={onRefresh}
    />
  );
  return { onRefresh, onOpen };
}

beforeEach(() => {
  window.localStorage.clear();
  vi.mocked(fetchMemoryHistory).mockResolvedValue([]);
  vi.mocked(fetchStagingNotes).mockResolvedValue([]);
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("Spec section", () => {
  it("lists the project's specs read only: id, title, status, file", async () => {
    vi.mocked(fetchMemorySpecs).mockResolvedValue([
      {
        id: "S-00045",
        title: "UI renewal",
        status: "open",
        file: "S-00045-ui-renewal.md",
      },
      {
        id: "S-00001",
        title: "Backend skeleton",
        status: "done",
        file: "archive/2026-10/S-00001.md",
      },
    ]);
    renderPanel();
    fireEvent.click(screen.getByRole("button", { name: "Spec" }));

    const list = await screen.findByRole("list", { name: "Specs" });
    expect(list.textContent).toContain("S-00045");
    expect(list.textContent).toContain("UI renewal");
    expect(list.textContent).toContain("Open");
    expect(list.textContent).toContain("S-00045-ui-renewal.md");
    expect(list.textContent).toContain("Done");
    expect(window.localStorage.getItem(VIEW_STORAGE_KEY)).toBe("specs");
  });

  it("says so when the project has no specs", async () => {
    vi.mocked(fetchMemorySpecs).mockResolvedValue([]);
    renderPanel();
    fireEvent.click(screen.getByRole("button", { name: "Spec" }));

    expect(await screen.findByText(/no specs\/INDEX.md/)).toBeTruthy();
  });
});

describe("segmented control", () => {
  it("defaults to Files and remembers the last choice", async () => {
    renderPanel();
    expect(
      screen.getByRole("button", { name: "Files" }).getAttribute("aria-current")
    ).toBe("page");
    fireEvent.click(screen.getByRole("button", { name: /Queue/ }));
    expect(window.localStorage.getItem(VIEW_STORAGE_KEY)).toBe("queue");
    cleanup();
    renderPanel();
    expect(
      screen.getByRole("button", { name: /Queue/ }).getAttribute("aria-current")
    ).toBe("page");
    await waitFor(() =>
      expect(screen.getByText(/No notes waiting/)).toBeTruthy()
    );
  });

  it("shows the pending count on the Queue segment", async () => {
    vi.mocked(fetchStagingNotes).mockResolvedValue([note(2), note(1)]);
    renderPanel();
    await waitFor(() => expect(screen.getByLabelText("2 queued")).toBeTruthy());
    expect(fetchStagingNotes).toHaveBeenCalledWith({
      status: "pending",
      limit: 100,
    });
  });
});

describe("history", () => {
  beforeEach(() => {
    window.localStorage.setItem(VIEW_STORAGE_KEY, "history");
    vi.mocked(fetchMemoryHistory).mockResolvedValue([
      commit({ sha: "aaa1111", undoable: true, notes: [4, 5] }),
      commit({ sha: "bbb2222", reverted_by: "ccc3333" }),
      commit({ sha: "ccc3333", subject: 'Revert "memory: change bbb2222"' }),
    ]);
  });

  it("renders subjects, labels, chips and Undo only where undoable", async () => {
    const { onOpen } = renderPanel();
    await waitFor(() =>
      expect(screen.getByText("change aaa1111")).toBeTruthy()
    );
    expect(screen.getByText("Undone")).toBeTruthy();
    expect(screen.getByText("Undo of change bbb2222")).toBeTruthy();
    const buttons = screen.getAllByRole("button", {
      name: "Undo this change",
    }) as HTMLButtonElement[];
    // undoable commit: enabled; reverted commit: disabled with a tooltip; revert commit: none
    expect(buttons).toHaveLength(2);
    expect(buttons.filter((b) => !b.disabled)).toHaveLength(1);
    expect(buttons.find((b) => b.disabled)?.title).toBe(
      "This change was already undone"
    );
    fireEvent.click(screen.getAllByText("profile.md")[0]);
    expect(onOpen).toHaveBeenCalledWith("profile.md");
  });

  it("groups the commits by day: Today, Yesterday, then the date", async () => {
    const at = (daysAgo: number) => {
      const day = new Date();
      day.setDate(day.getDate() - daysAgo);
      day.setHours(12, 0, 0, 0);
      return day.toISOString();
    };
    vi.mocked(fetchMemoryHistory).mockResolvedValue([
      commit({ sha: "t1", date: at(0) }),
      commit({ sha: "y1", date: at(1) }),
      commit({ sha: "o1", date: at(5) }),
    ]);
    renderPanel();
    await waitFor(() => screen.getByText("change t1"));
    const groups = screen.getAllByRole("region");
    expect(groups.map((g) => g.getAttribute("aria-label"))).toEqual([
      "Today",
      "Yesterday",
      new Date(at(5)).toLocaleDateString("en", {
        day: "numeric",
        month: "long",
        ...(new Date(at(5)).getFullYear() === new Date().getFullYear()
          ? {}
          : { year: "numeric" }),
      }),
    ]);
    expect(within(groups[0]).getByText("change t1")).toBeTruthy();
    expect(within(groups[1]).getByText("change y1")).toBeTruthy();
    expect(within(groups[2]).getByText("change o1")).toBeTruthy();
  });

  it("marks new notes with a dot once; the link to the notes stays", async () => {
    const first = renderPanel();
    await waitFor(() => screen.getByText("change aaa1111"));
    expect(screen.getAllByRole("img", { name: "New notes" })).toHaveLength(1);
    expect(
      screen.getAllByRole("button", { name: "applies 2 notes" })
    ).toHaveLength(1);
    // opening History marked them seen: the next visit shows no dot
    await waitFor(() =>
      expect(window.localStorage.getItem("chassis.memory.extractionSeen")).toBe(
        "5"
      )
    );
    cleanup();
    void first;
    renderPanel();
    await waitFor(() => screen.getByText("change aaa1111"));
    expect(screen.queryByRole("img", { name: "New notes" })).toBeNull();
    // the link to the notes stays on every commit that has them
    expect(
      screen.getAllByRole("button", { name: "applies 2 notes" })
    ).toHaveLength(1);
  });

  it("shows who made each commit", async () => {
    vi.mocked(fetchMemoryHistory).mockResolvedValue([
      commit({
        sha: "s1",
        source: "session",
        kind: "reasoning",
        provider: "c1",
      }),
      commit({ sha: "s2", source: "external/opencode" }),
      commit({ sha: "s3", source: "ui" }),
    ]);
    renderPanel();
    await waitFor(() => screen.getByText("change s1"));
    expect(screen.getByText("Lead · c1")).toBeTruthy();
    expect(screen.getByText("opencode (external)")).toBeTruthy();
    expect(screen.getByText("UI")).toBeTruthy();
  });

  it("asks for the whole history window", async () => {
    renderPanel();
    await waitFor(() =>
      expect(screen.getByText("change aaa1111")).toBeTruthy()
    );
    expect(vi.mocked(fetchMemoryHistory)).toHaveBeenCalledWith(500);
  });

  it("confirms, undoes, refreshes and toasts", async () => {
    vi.mocked(undoMemoryCommit).mockResolvedValue({
      sha: "ddd",
      reverted: "aaa1111",
      files: [],
    });
    const { onRefresh } = renderPanel();
    await waitFor(() => screen.getByText("change aaa1111"));
    fireEvent.click(
      screen.getAllByRole("button", { name: "Undo this change" })[0]
    );
    const dialog = screen.getByRole("alertdialog", {
      name: "Revert this change?",
    });
    expect(dialog.textContent).toContain("nothing is lost");
    expect(dialog.textContent).toContain("profile.md");
    fireEvent.click(dialog.querySelector(".button--primary") as HTMLElement);
    await waitFor(() =>
      expect(undoMemoryCommit).toHaveBeenCalledWith("aaa1111")
    );
    await waitFor(() =>
      expect(showSuccessToast).toHaveBeenCalledWith("Undone")
    );
    expect(onRefresh).toHaveBeenCalled();
    expect(vi.mocked(fetchMemoryHistory).mock.calls.length).toBeGreaterThan(1);
  });

  it.each([
    [
      "dirty",
      "These files have uncommitted edits — save or discard them first",
    ],
    ["conflict", "A later change touches the same lines: undo that one first"],
    ["already_reverted", "This change was already undone"],
    ["not_undoable", "This change can't be undone"],
  ])("maps 409 %s to a plain message", async (code, message) => {
    vi.mocked(undoMemoryCommit).mockRejectedValue(
      new ApiError(409, "x", { code, detail: "x" })
    );
    renderPanel();
    await waitFor(() => screen.getByText("change aaa1111"));
    fireEvent.click(
      screen.getAllByRole("button", { name: "Undo this change" })[0]
    );
    const dialog = screen.getByRole("alertdialog");
    fireEvent.click(dialog.querySelector(".button--primary") as HTMLElement);
    await waitFor(() =>
      expect(screen.getByRole("alert").textContent).toBe(message)
    );
  });

  it("jumps to the Queue filtered to the commit notes", async () => {
    vi.mocked(fetchStagingNotes).mockResolvedValue([
      note(6),
      note(5, { status: "flushed" }),
      note(4, { status: "flushed" }),
    ]);
    renderPanel();
    await waitFor(() =>
      screen.getByRole("button", { name: "applies 2 notes" })
    );
    fireEvent.click(screen.getByRole("button", { name: "applies 2 notes" }));
    await waitFor(() => expect(screen.getByText("note text 5")).toBeTruthy());
    expect(screen.getByText("note text 4")).toBeTruthy();
    expect(screen.queryByText("note text 6")).toBeNull();
  });
});

describe("queue", () => {
  beforeEach(() => {
    window.localStorage.setItem(VIEW_STORAGE_KEY, "queue");
  });

  it("renders notes with kind, status, reason, target and the pending hint", async () => {
    vi.mocked(fetchStagingNotes).mockResolvedValue([
      note(3, { kind: "forget" }),
      note(2, { status: "rejected", reason: "duplicate" }),
      note(1, { status: "flushed", reason: "undone" }),
    ]);
    renderPanel();
    await waitFor(() => screen.getByText("note text 3"));
    expect(screen.getByText("Forget")).toBeTruthy();
    expect(screen.getAllByText("Rejected").length).toBeGreaterThan(0);
    expect(screen.getByText("duplicate")).toBeTruthy();
    expect(screen.getByText("Undone")).toBeTruthy();
    expect(screen.getAllByText("profile.md").length).toBeGreaterThan(0);
    expect(
      screen.getByText(
        "Notes are written to the memory at once. Here you can see them, and undo from History."
      )
    ).toBeTruthy();
    expect(
      screen.queryByRole("button", { name: /^flush( now)?$/i })
    ).toBeNull();
  });

  it("filters by status and shows the empty state", async () => {
    renderPanel();
    await waitFor(() => screen.getByText(/No notes waiting/));
    fireEvent.click(screen.getByRole("button", { name: "Rejected" }));
    await waitFor(() =>
      expect(fetchStagingNotes).toHaveBeenCalledWith({
        status: "rejected",
        limit: 20,
        before_id: undefined,
      })
    );
    await waitFor(() =>
      expect(screen.getByText("No rejected notes.")).toBeTruthy()
    );
  });

  it("pages 20 at a time with Load more", async () => {
    const page1 = Array.from({ length: 20 }, (_, i) => note(40 - i));
    const page2 = [note(20), note(19)];
    vi.mocked(fetchStagingNotes).mockImplementation(async (q) => {
      if (q?.status === "pending" && q.limit === 100) return [];
      return q?.before_id === 21
        ? page2
        : q?.before_id === undefined
          ? page1
          : [];
    });
    renderPanel();
    await waitFor(() => screen.getByText("note text 40"));
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    await waitFor(() => expect(screen.getByText("note text 19")).toBeTruthy());
    expect(screen.queryByRole("button", { name: "Load more" })).toBeNull();
  });

  it("expands long text on click", async () => {
    vi.mocked(fetchStagingNotes).mockResolvedValue([note(1)]);
    renderPanel();
    const text = await screen.findByText("note text 1");
    expect(text.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(text);
    expect(text.getAttribute("aria-expanded")).toBe("true");
  });
});

describe("queue review", () => {
  beforeEach(() => {
    window.localStorage.setItem(VIEW_STORAGE_KEY, "queue");
  });

  const fromSession = (id: number, overrides: Partial<MemoryNote> = {}) =>
    note(id, {
      session_id: "S-1",
      source: "extraction/S-1",
      kind: "update",
      ...overrides,
    });

  it("applies a note and reloads", async () => {
    vi.mocked(fetchStagingNotes).mockResolvedValue([fromSession(1)]);
    const { onRefresh } = renderPanel();
    await waitFor(() => screen.getByText("note text 1"));
    fireEvent.click(screen.getByRole("button", { name: "Apply" }));
    await waitFor(() => expect(applyStagingNote).toHaveBeenCalledWith(1));
    await waitFor(() => expect(onRefresh).toHaveBeenCalled());
    expect(screen.getByText("extraction/S-1")).toBeTruthy();
  });

  it("edits the text and target before applying", async () => {
    vi.mocked(fetchStagingNotes).mockResolvedValue([fromSession(2)]);
    renderPanel();
    await waitFor(() => screen.getByText("note text 2"));
    fireEvent.click(screen.getByRole("button", { name: "Edit then apply" }));
    fireEvent.change(screen.getByLabelText("Note text"), {
      target: { value: "better" },
    });
    fireEvent.change(screen.getByLabelText("Target file"), {
      target: { value: "topics/a.md" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Apply" }));
    await waitFor(() =>
      expect(applyStagingNote).toHaveBeenCalledWith(2, {
        text: "better",
        target: "topics/a.md",
      })
    );
  });

  it("rejects with a reason", async () => {
    vi.mocked(fetchStagingNotes).mockResolvedValue([fromSession(3)]);
    renderPanel();
    await waitFor(() => screen.getByText("note text 3"));
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));
    fireEvent.change(screen.getByLabelText("Reason"), {
      target: { value: "duplicate" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));
    await waitFor(() =>
      expect(rejectStagingNote).toHaveBeenCalledWith(3, "duplicate")
    );
  });

  it("offers a bulk apply for a session with several pending notes", async () => {
    vi.mocked(fetchStagingNotes).mockResolvedValue([
      fromSession(5),
      fromSession(4),
    ]);
    renderPanel();
    await waitFor(() => screen.getByText("note text 5"));
    fireEvent.click(
      screen.getByRole("button", { name: "Apply all 2 from this session" })
    );
    await waitFor(() => expect(applySessionNotes).toHaveBeenCalledWith("S-1"));
  });

  it("shows why an apply failed and keeps the note", async () => {
    vi.mocked(applyStagingNote).mockRejectedValueOnce(
      new Error("rejected:secret")
    );
    vi.mocked(fetchStagingNotes).mockResolvedValue([fromSession(6)]);
    renderPanel();
    await waitFor(() => screen.getByText("note text 6"));
    fireEvent.click(screen.getByRole("button", { name: "Apply" }));
    await waitFor(() =>
      expect(showErrorToast).toHaveBeenCalledWith(
        "Could not apply: rejected:secret"
      )
    );
  });

  it("lets an undone note be applied again but not a rejected one", async () => {
    vi.mocked(fetchStagingNotes).mockResolvedValue([
      fromSession(8, { status: "flushed", reason: "undone" }),
      fromSession(7, { status: "rejected", reason: "no" }),
    ]);
    renderPanel();
    await waitFor(() => screen.getByText("note text 8"));
    expect(screen.getAllByRole("button", { name: "Apply" })).toHaveLength(1);
  });
});
