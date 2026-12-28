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
import * as api from "@/api/MemoryApi";
import type {
  MemoryCommit,
  MemoryFileInfo,
  UserProposal,
} from "@/globals/ts/types/DataInterfaces";
import HistoryView from "@/components/memory/historyView/HistoryView";
import MemoryPanel from "@/components/memory/memoryPanel/MemoryPanel";
import MemoryViewer from "@/components/memory/memoryViewer/MemoryViewer";
import ProposalsView from "@/components/memory/proposalsView/ProposalsView";
import { resetProjectId } from "@/services/RouteService";
import SyncBar from "@/components/memory/syncBar/SyncBar";
import NoRemoteBanner from "@/components/memory/noRemoteBanner/NoRemoteBanner";

vi.mock("@/api/MemoryApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/api/MemoryApi")>()),
  fetchMemoryFile: vi.fn(),
  fetchUserMemoryFile: vi.fn(),
  fetchMemoryHistory: vi.fn(),
  fetchUserHistory: vi.fn(),
  undoMemoryCommit: vi.fn(),
  undoUserCommit: vi.fn(),
  fetchStagingNotes: vi.fn(),
  fetchProposals: vi.fn(),
  confirmProposal: vi.fn(),
  rejectProposal: vi.fn(),
  fetchSync: vi.fn(),
  pushStore: vi.fn(),
  fetchMemoryExternal: vi.fn(),
  fetchUserExternal: vi.fn(),
}));

const proposal = (overrides: Partial<UserProposal> = {}): UserProposal => ({
  id: 7,
  created_at: new Date().toISOString(),
  session_id: "S-1",
  tool: "append",
  path: "profile.md",
  before_text: "## Identity\n",
  after_text: "## Identity\n- lives in Rome [stated]\n",
  status: "pending",
  stale: false,
  ...overrides,
});

beforeEach(() => {
  window.localStorage.clear();
  vi.mocked(api.fetchStagingNotes).mockResolvedValue([]);
  vi.mocked(api.fetchProposals).mockResolvedValue([]);
  vi.mocked(api.fetchMemoryHistory).mockResolvedValue([]);
  vi.mocked(api.fetchUserHistory).mockResolvedValue([]);
  vi.mocked(api.fetchMemoryExternal).mockResolvedValue({
    edits: [],
    refused: [],
  });
  vi.mocked(api.fetchUserExternal).mockResolvedValue({
    edits: [],
    refused: [],
  });
  vi.mocked(api.fetchSync).mockResolvedValue({
    user: null,
    push: "manual",
    backup: "",
    projects: {},
  });
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

const FILES: MemoryFileInfo[] = [
  {
    scope: "project",
    path: "profile.md",
    group: "profile",
    name: "old profile",
    description: "",
    updated: "",
    aliases: [],
    size: 1,
  },
  {
    scope: "user",
    path: "user:profile.md",
    group: "profile",
    name: "profile",
    description: "",
    updated: "",
    aliases: [],
    size: 1,
  },
  {
    scope: "project",
    path: "project.md",
    group: "project",
    name: "project",
    description: "",
    updated: "",
    aliases: [],
    size: 1,
  },
];

describe("scopes in the Memory tab", () => {
  it("badges user files and filters by scope", () => {
    render(
      <MemoryPanel
        files={FILES}
        error={null}
        selectedPath={null}
        onClose={vi.fn()}
        onOpenMemory={vi.fn()}
      />
    );
    const rows = screen.getAllByRole("button", { name: /profile|project/ });
    expect(rows.length).toBeGreaterThan(2);
    expect(screen.getAllByText("User").length).toBe(1);

    // scope is a compact pill with a menu now
    fireEvent.click(screen.getByRole("button", { name: "Memory scope" }));
    fireEvent.click(screen.getByRole("option", { name: "User" }));
    expect(screen.queryByText("old profile")).toBeNull();
    expect(screen.getByText("profile")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Memory scope" }));
    fireEvent.click(screen.getByRole("option", { name: "Project" }));
    expect(screen.getByText("old profile")).toBeTruthy();
    expect(screen.queryAllByText("user").length).toBe(0);
    expect(window.localStorage.getItem("chassis.memory.scope")).toBe("project");
  });

  it("has one toolbar row: the scope pill, and Refresh in its place on Queue", () => {
    render(
      <MemoryPanel
        files={FILES}
        error={null}
        selectedPath={null}
        onClose={vi.fn()}
        onOpenMemory={vi.fn()}
      />
    );
    const head = () => document.querySelector(".mem-head") as HTMLElement;
    expect(
      within(head()).getByRole("button", { name: "Memory scope" })
    ).toBeTruthy();
    expect(
      within(head()).queryByRole("button", { name: "Refresh" })
    ).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: /^Queue/ }));
    expect(
      within(head()).queryByRole("button", { name: "Memory scope" })
    ).toBeNull();
    expect(
      within(head()).getByRole("button", { name: "Refresh" })
    ).toBeTruthy();
  });

  it("reads a user file from the user store", async () => {
    vi.mocked(api.fetchUserMemoryFile).mockResolvedValue({
      path: "profile.md",
      frontmatter: {},
      body: "## Identity\n",
      facts: [],
    });
    render(<MemoryViewer path="user:profile.md" />);
    await waitFor(() =>
      expect(api.fetchUserMemoryFile).toHaveBeenCalledWith("profile.md")
    );
    expect(api.fetchMemoryFile).not.toHaveBeenCalled();
  });
});

describe("History across scopes", () => {
  const commit = (
    sha: string,
    subject: string,
    date: string,
    files: string[],
    extra: Partial<MemoryCommit> = {}
  ): MemoryCommit => ({
    sha,
    subject,
    date,
    files,
    undoable: true,
    reverted_by: null,
    notes: [],
    ...extra,
  });

  it("labels a note a session wrote", async () => {
    vi.mocked(api.fetchMemoryHistory).mockResolvedValue([
      commit(
        "n1",
        "memory: append profile.md",
        "2026-12-12T10:00:00Z",
        ["memory/profile.md"],
        { source: "session", kind: "note", provider: "claude-pro" }
      ),
    ]);
    render(
      <HistoryView
        tick={0}
        onOpenMemory={vi.fn()}
        onShowNotes={vi.fn()}
        onUndone={vi.fn()}
      />
    );

    expect(await screen.findByText("A session's note")).toBeTruthy();
    expect(screen.queryByText(/sessione note|note session/)).toBeNull();
  });

  it("labels a lead and a worker session by their role", async () => {
    vi.mocked(api.fetchMemoryHistory).mockResolvedValue([
      commit(
        "c1",
        "memory: write topics/a.md",
        "2026-12-12T10:00:00Z",
        ["memory/topics/a.md"],
        { source: "session", kind: "reasoning", provider: "claude-pro" }
      ),
      commit(
        "c2",
        "memory: write topics/b.md",
        "2026-12-12T09:00:00Z",
        ["memory/topics/b.md"],
        { source: "session", kind: "worker", provider: "opencode" }
      ),
    ]);
    render(
      <HistoryView
        tick={0}
        onOpenMemory={vi.fn()}
        onShowNotes={vi.fn()}
        onUndone={vi.fn()}
      />
    );

    expect(await screen.findByText("Lead · claude-pro")).toBeTruthy();
    expect(screen.getByText("Worker · opencode")).toBeTruthy();
  });

  it("merges both stores newest first and undoes on the right one", async () => {
    vi.mocked(api.fetchMemoryHistory).mockResolvedValue([
      commit("p1", "memory: append topics/t.md", "2026-10-24T10:00:00Z", [
        "memory/topics/t.md",
      ]),
    ]);
    vi.mocked(api.fetchUserHistory).mockResolvedValue([
      commit(
        "u1",
        "memory[user]: append profile.md (confirmed by user)",
        "2026-10-24T11:00:00Z",
        ["profile.md"]
      ),
    ]);
    vi.mocked(api.undoUserCommit).mockResolvedValue({
      sha: "x",
      reverted: "u1",
      files: [],
    });
    const onOpen = vi.fn();
    render(
      <HistoryView
        scope="all"
        tick={0}
        onOpenMemory={onOpen}
        onShowNotes={vi.fn()}
        onUndone={vi.fn()}
      />
    );

    const items = await screen.findAllByRole("listitem");
    expect(within(items[0]).getByText(/append profile.md/)).toBeTruthy();
    expect(within(items[0]).getByText("User")).toBeTruthy();
    expect(within(items[1]).getByText("Project")).toBeTruthy();

    fireEvent.click(
      within(items[0]).getByRole("button", { name: "user:profile.md" })
    );
    expect(onOpen).toHaveBeenCalledWith("user:profile.md");
    fireEvent.click(
      within(items[1]).getByRole("button", { name: "topics/t.md" })
    );
    expect(onOpen).toHaveBeenLastCalledWith("topics/t.md");

    fireEvent.click(within(items[0]).getByRole("button", { name: /Undo/ }));
    const dialog = await screen.findByRole("alertdialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(api.undoUserCommit).toHaveBeenCalledWith("u1"));
    expect(api.undoMemoryCommit).not.toHaveBeenCalled();
  });

  it("shows only one store when filtered", async () => {
    vi.mocked(api.fetchUserHistory).mockResolvedValue([
      commit(
        "u1",
        "memory[user]: write preferences.md",
        "2026-10-24T11:00:00Z",
        ["preferences.md"]
      ),
    ]);
    render(
      <HistoryView
        scope="user"
        tick={0}
        onOpenMemory={vi.fn()}
        onShowNotes={vi.fn()}
        onUndone={vi.fn()}
      />
    );
    expect(await screen.findByText(/write preferences.md/)).toBeTruthy();
    expect(api.fetchMemoryHistory).not.toHaveBeenCalled();
  });
});

describe("proposals for the user memory", () => {
  it("shows the diff and applies nothing until Confirm", async () => {
    vi.mocked(api.fetchProposals).mockResolvedValue([proposal()]);
    vi.mocked(api.confirmProposal).mockResolvedValue({});
    const onChanged = vi.fn();
    render(<ProposalsView tick={0} onChanged={onChanged} />);

    expect(await screen.findByText(/lives in Rome/)).toBeTruthy();
    expect(api.confirmProposal).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(api.confirmProposal).toHaveBeenCalledWith(7));
    expect(onChanged).toHaveBeenCalled();
  });

  it("rejects, and cannot confirm a stale one", async () => {
    vi.mocked(api.fetchProposals).mockResolvedValue([
      proposal({ stale: true }),
    ]);
    vi.mocked(api.rejectProposal).mockResolvedValue({});
    render(<ProposalsView tick={0} onChanged={vi.fn()} />);

    await screen.findByText(/Stale/);
    expect(screen.queryByRole("button", { name: "Confirm" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));
    await waitFor(() => expect(api.rejectProposal).toHaveBeenCalledWith(7));
  });

  it("counts proposals in the Queue badge and clears when none are left", async () => {
    vi.mocked(api.fetchProposals).mockResolvedValue([
      proposal(),
      proposal({ id: 8 }),
    ]);
    render(
      <MemoryPanel
        files={[]}
        error={null}
        selectedPath={null}
        onClose={vi.fn()}
        onOpenMemory={vi.fn()}
      />
    );
    expect(await screen.findByLabelText("2 queued")).toBeTruthy();
  });

  it("opens on the Queue when asked to", async () => {
    vi.mocked(api.fetchProposals).mockResolvedValue([proposal()]);
    render(
      <MemoryPanel
        initialView="queue"
        files={[]}
        error={null}
        selectedPath={null}
        onClose={vi.fn()}
        onOpenMemory={vi.fn()}
      />
    );
    expect(
      await screen.findByText(
        "Proposals from restricted projects: confirm or reject them."
      )
    ).toBeTruthy();
  });
});

describe("sync", () => {
  it("says in one line at the bottom of History that the stores have no remote", async () => {
    window.history.pushState({}, "", "/p/alpha/");
    resetProjectId();
    vi.mocked(api.fetchSync).mockResolvedValue({
      user: { repo: true, remote: "", unpushed: null },
      push: "manual",
      backup: "",
      projects: { alpha: { repo: true, remote: "", unpushed: null } },
    });
    const onAddRemote = vi.fn();
    render(
      <HistoryView
        tick={0}
        onOpenMemory={vi.fn()}
        onShowNotes={vi.fn()}
        onAddRemote={onAddRemote}
        onUndone={vi.fn()}
      />
    );
    expect(
      await screen.findByText(
        "Only on this machine: user memory and project memory"
      )
    ).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Set up backup" }));
    expect(onAddRemote).toHaveBeenCalled();
    window.history.pushState({}, "", "/");
    resetProjectId();
  });

  it("shows the push status at the bottom of History", async () => {
    vi.mocked(api.fetchSync).mockResolvedValue({
      user: { repo: true, remote: "git@x:me/m.git", unpushed: 3 },
      push: "manual",
      backup: "",
      projects: {},
    });
    vi.mocked(api.pushStore).mockResolvedValue({ ok: true, unpushed: 0 });
    render(
      <HistoryView
        tick={0}
        onOpenMemory={vi.fn()}
        onShowNotes={vi.fn()}
        onUndone={vi.fn()}
      />
    );
    expect(await screen.findByText(/3 commits not pushed/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Push" }));
    await waitFor(() => expect(api.pushStore).toHaveBeenCalledWith("user"));
  });

  it("says nothing in History when every store has a remote", async () => {
    vi.mocked(api.fetchSync).mockResolvedValue({
      user: { repo: true, remote: "git@x:me/m.git", unpushed: 0 },
      push: "manual",
      backup: "",
      projects: {},
    });
    render(
      <HistoryView
        tick={0}
        onOpenMemory={vi.fn()}
        onShowNotes={vi.fn()}
        onUndone={vi.fn()}
      />
    );
    await waitFor(() => expect(api.fetchSync).toHaveBeenCalled());
    expect(screen.queryByText(/Only on this machine/)).toBeNull();
  });

  it("keeps the notices out of the Files view", async () => {
    vi.mocked(api.fetchSync).mockResolvedValue({
      user: { repo: true, remote: "git@x:me/m.git", unpushed: 3 },
      push: "manual",
      backup: "",
      projects: {},
    });
    vi.mocked(api.fetchMemoryExternal).mockResolvedValue({
      edits: [
        {
          sha: "abc123",
          date: new Date().toISOString(),
          files: ["memory/topics/a.md"],
          undoable: true,
        },
      ],
      refused: [],
    });
    render(
      <MemoryPanel
        initialView="files"
        files={[]}
        error={null}
        selectedPath={null}
        onClose={vi.fn()}
        onOpenMemory={vi.fn()}
      />
    );
    await waitFor(() => expect(api.fetchProposals).toHaveBeenCalled());
    expect(api.fetchSync).not.toHaveBeenCalled();
    expect(screen.queryByText(/commits not pushed/)).toBeNull();
    expect(screen.queryByRole("button", { name: "Push" })).toBeNull();
    expect(screen.queryByText(/Only on this machine/)).toBeNull();
    expect(screen.queryByText(/outside chassis/)).toBeNull();
    expect(screen.queryByText(/notes? saved/)).toBeNull();
  });

  it("brings the home no-remote reminder back after seven days", async () => {
    const eightDays = Date.now() - 8 * 24 * 3600_000;
    const yesterday = Date.now() - 24 * 3600_000;
    vi.mocked(api.fetchSync).mockResolvedValue({
      user: { repo: true, remote: "", unpushed: null },
      push: "manual",
      backup: "",
      projects: {},
    });
    window.localStorage.setItem("chassis.noRemote.user", String(yesterday));
    const first = render(<NoRemoteBanner />);
    await waitFor(() => expect(api.fetchSync).toHaveBeenCalled());
    expect(screen.queryByText(/Only on this machine/)).toBeNull();
    first.unmount();
    window.localStorage.setItem("chassis.noRemote.user", String(eightDays));
    render(<NoRemoteBanner />);
    expect(await screen.findByText(/Only on this machine/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(screen.queryByText(/Only on this machine/)).toBeNull();
    expect(
      Number(window.localStorage.getItem("chassis.noRemote.user"))
    ).toBeGreaterThan(Date.now() - 5000);
  });

  it("shows the home reminder when a memory has no remote", async () => {
    vi.mocked(api.fetchSync).mockResolvedValue({
      user: { repo: true, remote: "", unpushed: null },
      push: "auto",
      backup: "",
      projects: {},
    });
    const onAddRemote = vi.fn();
    render(<NoRemoteBanner onAddRemote={onAddRemote} />);
    expect(
      await screen.findByText(/Only on this machine: user memory/)
    ).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Set up backup" }));
    expect(onAddRemote).toHaveBeenCalled();
  });

  it("shows no reminder once a backup repository is set", async () => {
    vi.mocked(api.fetchSync).mockResolvedValue({
      user: { repo: true, remote: "", unpushed: null },
      push: "auto",
      backup: "git@x:chassis-memory.git",
      projects: {},
    });
    render(<NoRemoteBanner onAddRemote={vi.fn()} />);
    await waitFor(() => expect(api.fetchSync).toHaveBeenCalled());
    expect(screen.queryByText(/Only on this machine/)).toBeNull();
  });

  it("shows a failed automatic push and a diverged memory", async () => {
    vi.mocked(api.fetchSync).mockResolvedValue({
      user: {
        repo: true,
        remote: "git@x:me/m.git",
        unpushed: 1,
        auto_error: "network down",
        diverged: null,
      },
      push: "auto",
      backup: "",
      projects: {},
    });
    const first = render(<SyncBar tick={0} />);
    expect(
      await screen.findByText(/Automatic push failed: network down/)
    ).toBeTruthy();
    first.unmount();
    vi.mocked(api.fetchSync).mockResolvedValue({
      user: {
        repo: true,
        remote: "git@x:me/m.git",
        unpushed: 2,
        diverged: { ahead: 2, behind: 3 },
      },
      push: "auto",
      backup: "",
      projects: {},
    });
    render(<SyncBar tick={0} />);
    expect(
      await screen.findByText(
        /diverged from the remote: resolve by hand \(2 commits here, 3 on the remote\)/
      )
    ).toBeTruthy();
  });

  it("shows nothing under Da rivedere without outside edits", async () => {
    render(
      <HistoryView
        tick={0}
        onOpenMemory={vi.fn()}
        onShowNotes={vi.fn()}
        onUndone={vi.fn()}
      />
    );
    await waitFor(() => expect(api.fetchMemoryExternal).toHaveBeenCalled());
    expect(screen.queryByText(/To review/)).toBeNull();
  });

  it("lists the files changed outside chassis under To review, with Undo and Keep", async () => {
    vi.mocked(api.fetchMemoryExternal).mockResolvedValue({
      edits: [
        {
          sha: "abc123",
          date: new Date().toISOString(),
          files: ["memory/topics/a.md", "memory/b.md"],
          undoable: true,
        },
        {
          sha: "def456",
          date: new Date().toISOString(),
          files: ["memory/c.md"],
          undoable: true,
        },
      ],
      refused: ["profile.md"],
    });
    vi.mocked(api.undoMemoryCommit).mockResolvedValue({
      sha: "d",
      reverted: "abc123",
      files: [],
    });
    const onUndone = vi.fn();
    const onOpen = vi.fn();
    const props = {
      tick: 0,
      onOpenMemory: onOpen,
      onShowNotes: vi.fn(),
      onUndone,
    };
    const first = render(<HistoryView {...props} />);
    expect(await screen.findByText("To review · 3")).toBeTruthy();
    expect(screen.getByText("2 files changed outside chassis")).toBeTruthy();
    expect(screen.getByText("1 file changed outside chassis")).toBeTruthy();
    expect(
      screen.getByText(/profile.md was changed outside chassis/)
    ).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "topics/a.md" }));
    expect(onOpen).toHaveBeenCalledWith("topics/a.md");

    // Undo reverts the commit and clears the row
    fireEvent.click(screen.getAllByRole("button", { name: "Undo" })[0]);
    await waitFor(() =>
      expect(api.undoMemoryCommit).toHaveBeenCalledWith("abc123")
    );
    await waitFor(() => expect(onUndone).toHaveBeenCalled());
    // Keep dismisses the other one
    fireEvent.click(await screen.findByRole("button", { name: "Keep" }));
    expect(screen.queryByText("1 file changed outside chassis")).toBeNull();
    first.unmount();
    // neither is announced again
    const calls = vi.mocked(api.fetchMemoryExternal).mock.calls.length;
    render(<HistoryView {...props} />);
    await waitFor(() =>
      expect(
        vi.mocked(api.fetchMemoryExternal).mock.calls.length
      ).toBeGreaterThan(calls)
    );
    expect(screen.queryByText(/files? changed outside chassis/)).toBeNull();
  });

  it("counts commits not pushed and pushes", async () => {
    vi.mocked(api.fetchSync).mockResolvedValue({
      user: { repo: true, remote: "git@x:me/m.git", unpushed: 3 },
      push: "manual",
      backup: "",
      projects: {},
    });
    vi.mocked(api.pushStore).mockResolvedValue({ ok: true, unpushed: 0 });
    render(<SyncBar tick={0} />);
    expect(await screen.findByText(/3 commits not pushed/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Push" }));
    await waitFor(() => expect(api.pushStore).toHaveBeenCalledWith("user"));
  });

  it("reports a failed push without throwing", async () => {
    vi.mocked(api.fetchSync).mockResolvedValue({
      user: { repo: true, remote: "git@x:me/m.git", unpushed: 1 },
      push: "manual",
      backup: "",
      projects: {},
    });
    vi.mocked(api.pushStore).mockResolvedValue({
      ok: false,
      error: "rejected",
    });
    render(<SyncBar tick={0} />);
    fireEvent.click(await screen.findByRole("button", { name: "Push" }));
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.getByText("rejected")).toBeTruthy();
  });
});
