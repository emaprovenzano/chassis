// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import {
  deleteSession,
  emptyTrash,
  listTrash,
  purgeTrash,
  restoreTrashed,
  updateSessionTitle,
} from "@/api/SessionsApi";
import RecapView from "./RecapView";
import { RECAP_PAGE } from "./usePaged";
import { makeRun } from "@/testing/runs";

vi.mock("@/api/SessionsApi", () => ({
  deleteSession: vi.fn().mockResolvedValue(undefined),
  listTrash: vi.fn().mockResolvedValue([]),
  restoreTrashed: vi.fn().mockResolvedValue(undefined),
  purgeTrash: vi.fn().mockResolvedValue({ deleted: 1 }),
  emptyTrash: vi.fn().mockResolvedValue(undefined),
  updateSessionTitle: vi.fn().mockResolvedValue({}),
}));

function run(
  overrides: Partial<RunSummary> & Pick<RunSummary, "run_id">
): RunSummary {
  return makeRun({
    task: overrides.run_id,
    kind: "session",
    connection: "claude-pro",
    model: "opus",
    cwd: "/workspace",
    status: "done",
    started_at: "2026-10-20T10:00:00Z",
    repo: null,
    branch: null,
    pid: null,
    ended_at: null,
    parent: null,
    effective_status: "done",
    elapsed_s: 65,
    now: null,
    cost_usd: null,
    num_turns: null,
    ...overrides,
  });
}

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

const RUNS = [
  run({
    run_id: "O-1",
    title: "Old orch",
    tier: "orchestrator",
    started_at: "2026-10-20T08:00:00Z",
  }),
  run({
    run_id: "O-2",
    title: "New orch",
    tier: "orchestrator",
    started_at: "2026-10-20T09:00:00Z",
  }),
  run({
    run_id: "W-1",
    title: "Worker one",
    tier: "subshell",
    parent: "O-1",
    kind: "worker",
  }),
];

function setup() {
  const handlers = {
    onOpenOrchestrator: vi.fn(),
    onOpenSubShell: vi.fn(),
    onClose: vi.fn(),
  };
  render(<RecapView runs={RUNS} {...handlers} />);
  return handlers;
}

describe("RecapView cleanup", () => {
  it("selects sessions and deletes them after a confirmation, skipping pinned ones", async () => {
    const onDeleted = vi.fn();
    render(
      <RecapView
        runs={[
          ...RUNS,
          run({
            run_id: "O-3",
            title: "Kept",
            tier: "orchestrator",
            pinned: true,
          }),
        ]}
        onOpenOrchestrator={vi.fn()}
        onOpenSubShell={vi.fn()}
        onClose={vi.fn()}
        onDeleted={onDeleted}
      />
    );
    fireEvent.click(screen.getByRole("button", { name: "Select" }));
    expect(
      (
        screen.getByRole("checkbox", {
          name: "Select Kept",
        }) as HTMLInputElement
      ).disabled
    ).toBe(true);
    fireEvent.click(screen.getByRole("checkbox", { name: "Select Old orch" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Select New orch" }));
    expect(screen.getByText("2 selected")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    expect(await screen.findByText("Delete 2 sessions?")).toBeTruthy();
    fireEvent.click(screen.getAllByRole("button", { name: "Delete" }).at(-1)!);
    await waitFor(() => expect(deleteSession).toHaveBeenCalledTimes(2));
    expect(onDeleted).toHaveBeenCalledWith(["O-1", "O-2"]);
  });

  it("shows the trash in its own tab and restores from it", async () => {
    vi.mocked(listTrash).mockResolvedValue([
      {
        run_id: "S-9",
        title: "old test",
        kind: "session",
        deleted_at: "2026-10-22T10:00:00Z",
      },
    ]);
    const { onOpenSubShell, ...rest } = {
      onOpenSubShell: vi.fn(),
      onOpenOrchestrator: vi.fn(),
      onClose: vi.fn(),
    };
    render(<RecapView runs={RUNS} onOpenSubShell={onOpenSubShell} {...rest} />);
    expect(screen.queryByText("old test")).toBeNull();
    fireEvent.click(screen.getByRole("tab", { name: "Trash" }));
    expect(await screen.findByText("old test")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Restore" }));
    await waitFor(() => expect(restoreTrashed).toHaveBeenCalledWith("S-9"));
    fireEvent.click(screen.getByRole("button", { name: "Empty trash" }));
    expect(emptyTrash).not.toHaveBeenCalled();
    expect(await screen.findByText("Empty the trash?")).toBeTruthy();
    fireEvent.click(
      screen.getAllByRole("button", { name: "Empty trash" }).at(-1)!
    );
    await waitFor(() => expect(emptyTrash).toHaveBeenCalled());
  });

  it("selects trashed sessions with Select all and deletes them for good", async () => {
    vi.mocked(listTrash).mockResolvedValue([
      {
        run_id: "S-8",
        title: "first gone",
        kind: "session",
        deleted_at: "2026-10-22T10:00:00Z",
      },
      {
        run_id: "S-9",
        title: "second gone",
        kind: "session",
        deleted_at: "2026-10-22T10:00:00Z",
      },
    ]);
    render(
      <RecapView
        runs={RUNS}
        onOpenSubShell={vi.fn()}
        onOpenOrchestrator={vi.fn()}
        onClose={vi.fn()}
      />
    );
    fireEvent.click(screen.getByRole("tab", { name: "Trash" }));
    await screen.findByText("first gone");

    fireEvent.click(screen.getByRole("button", { name: "Select" }));
    expect(screen.queryByRole("button", { name: "Restore" })).toBeNull();
    expect(screen.getByText("0 selected")).toBeTruthy();
    fireEvent.click(screen.getByRole("checkbox", { name: "Select all" }));
    expect(screen.getByText("2 selected")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Delete forever" }));
    expect(await screen.findByText("Delete 2 sessions forever?")).toBeTruthy();
    fireEvent.click(
      screen.getAllByRole("button", { name: "Delete forever" }).at(-1)!
    );
    await waitFor(() =>
      expect(purgeTrash).toHaveBeenCalledWith(["S-8", "S-9"])
    );
  });

  it("shows the sessions a page at a time", () => {
    const many = Array.from({ length: RECAP_PAGE + 5 }, (_, index) =>
      run({
        run_id: `O-${index}`,
        title: `Orch ${index}`,
        tier: "orchestrator",
      })
    );
    render(
      <RecapView
        runs={many}
        onOpenOrchestrator={vi.fn()}
        onOpenSubShell={vi.fn()}
        onClose={vi.fn()}
      />
    );
    expect(RECAP_PAGE).toBeLessThanOrEqual(15);
    expect(document.querySelectorAll(".recap-open")).toHaveLength(RECAP_PAGE);
    expect(screen.getByText("Page 1 of 2")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(document.querySelectorAll(".recap-open")).toHaveLength(5);
    expect(screen.getByText("Page 2 of 2")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Previous" }));
    expect(document.querySelectorAll(".recap-open")).toHaveLength(RECAP_PAGE);
  });

  it("names the runs without orchestrator by what they are, and pages each list", () => {
    const workers = Array.from({ length: RECAP_PAGE + 3 }, (_, index) =>
      run({ run_id: `W-${index}`, title: `Worker ${index}`, tier: "subshell" })
    );
    const external = run({
      run_id: "X-1",
      title: "From outside",
      kind: "external",
      tier: "subshell",
    });
    render(
      <RecapView
        runs={[...workers, external]}
        onOpenOrchestrator={vi.fn()}
        onOpenSubShell={vi.fn()}
        onClose={vi.fn()}
      />
    );
    expect(screen.getByText(`Workers · ${RECAP_PAGE + 3}`)).toBeTruthy();
    expect(screen.getByText("Other sessions · 1")).toBeTruthy();
    expect(screen.queryByText(/Without orchestrator/)).toBeNull();
    expect(document.querySelectorAll(".recap-sub")).toHaveLength(
      RECAP_PAGE + 1
    );
    expect(screen.getByText("Page 1 of 2")).toBeTruthy();
    expect(screen.queryByText("Page 1 of 1")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(document.querySelectorAll(".recap-sub")).toHaveLength(3 + 1);
    expect(screen.getByText("Page 2 of 2")).toBeTruthy();
  });

  it("gives an orchestrator without sub-sessions no expander", () => {
    render(
      <RecapView
        runs={[run({ run_id: "O-9", title: "Alone", tier: "orchestrator" })]}
        onOpenOrchestrator={vi.fn()}
        onOpenSubShell={vi.fn()}
        onClose={vi.fn()}
      />
    );
    expect(screen.getByText("Alone")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Expand/ })).toBeNull();
  });
});

describe("RecapView", () => {
  it("lists every orchestrator, newest first, with sub-shells collapsed", () => {
    setup();
    const titles = Array.from(
      document.querySelectorAll(".recap-open .recap-title")
    ).map((item) => item.textContent);
    expect(titles).toEqual(["New orch", "Old orch"]);
    expect(screen.queryByText("Worker one")).toBeNull();
  });

  it("expands an orchestrator to its sub-shells and opens one", () => {
    const { onOpenSubShell } = setup();
    fireEvent.click(screen.getByRole("button", { name: "Expand Old orch" }));
    expect(screen.getByText("01:05")).toBeTruthy();
    fireEvent.click(screen.getByText("Worker one"));
    expect(onOpenSubShell).toHaveBeenCalledWith("W-1");
  });

  it("opens an orchestrator when its row is clicked", () => {
    const { onOpenOrchestrator } = setup();
    fireEvent.click(screen.getByText("Old orch"));
    expect(onOpenOrchestrator).toHaveBeenCalledWith("O-1");
  });

  it("renames an orchestrator and a worker in place", async () => {
    setup();
    for (const [button, name] of [
      ["Rename Old orch", "O-1"],
      ["Rename Worker one", "W-1"],
    ]) {
      if (name === "W-1") {
        fireEvent.click(
          screen.getByRole("button", { name: "Expand Old orch" })
        );
      }
      fireEvent.click(screen.getByRole("button", { name: button }));
      const input = screen.getByRole("textbox", { name: button });
      fireEvent.change(input, { target: { value: `New ${name}` } });
      fireEvent.keyDown(input, { key: "Enter" });
      await waitFor(() =>
        expect(updateSessionTitle).toHaveBeenCalledWith(name, `New ${name}`)
      );
      expect(screen.queryByRole("textbox", { name: button })).toBeNull();
    }
  });
});

describe("RecapView toolbar", () => {
  function renderRuns(runs: RunSummary[]) {
    render(
      <RecapView
        runs={runs}
        onOpenOrchestrator={vi.fn()}
        onOpenSubShell={vi.fn()}
        onClose={vi.fn()}
      />
    );
  }

  it("shows no Empty trash button when the trash is empty", async () => {
    vi.mocked(listTrash).mockResolvedValue([]);
    renderRuns(RUNS);
    fireEvent.click(screen.getByRole("tab", { name: "Trash" }));
    expect(await screen.findByText("The trash is empty.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Empty trash" })).toBeNull();
  });

  it("has Select all, the count, a disabled Delete and Cancel in select mode", () => {
    renderRuns(RUNS);
    fireEvent.click(screen.getByRole("button", { name: "Select" }));

    expect(screen.queryByRole("button", { name: "Select" })).toBeNull();
    expect(screen.getByRole("checkbox", { name: "Select all" })).toBeTruthy();
    expect(screen.getByText("0 selected")).toBeTruthy();
    expect(
      (
        screen.getByRole("button", {
          name: "Delete",
        }) as HTMLButtonElement
      ).disabled
    ).toBe(true);

    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.getByRole("button", { name: "Select" })).toBeTruthy();
    expect(screen.queryByRole("checkbox", { name: "Select all" })).toBeNull();
  });

  it("Select all checks every page, Workers and Other sessions, and clears them", async () => {
    const many = Array.from({ length: RECAP_PAGE + 1 }, (_, index) =>
      run({
        run_id: `O-${index}`,
        title: `Orch ${index}`,
        tier: "orchestrator",
      })
    );
    const worker = run({
      run_id: "W-1",
      title: "Worker one",
      kind: "session",
      session_kind: "worker",
      tier: "subshell",
      parent: null,
    });
    const other = run({
      run_id: "X-1",
      title: "Other one",
      kind: "external",
      tier: "subshell",
      parent: null,
    });
    renderRuns([...many, worker, other]);
    fireEvent.click(screen.getByRole("button", { name: "Select" }));

    const allBox = screen.getByRole("checkbox", {
      name: "Select all",
    }) as HTMLInputElement;
    fireEvent.click(allBox);
    expect(screen.getByText(`${many.length + 2} selected`)).toBeTruthy();
    expect(
      (
        screen.getByRole("checkbox", {
          name: "Select Worker one",
        }) as HTMLInputElement
      ).checked
    ).toBe(true);
    expect(
      (
        screen.getByRole("checkbox", {
          name: "Select Other one",
        }) as HTMLInputElement
      ).checked
    ).toBe(true);

    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(
      (
        screen.getByRole("checkbox", {
          name: "Select Orch 12",
        }) as HTMLInputElement
      ).checked
    ).toBe(true);

    fireEvent.click(allBox);
    expect(screen.getByText("0 selected")).toBeTruthy();
    expect(
      (
        screen.getByRole("checkbox", {
          name: "Select Orch 12",
        }) as HTMLInputElement
      ).checked
    ).toBe(false);

    fireEvent.click(screen.getByRole("button", { name: "Previous" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Select Orch 0" }));
    await waitFor(() => expect(allBox.indeterminate).toBe(true));
    expect(allBox.checked).toBe(false);
  });

  it("leaves pinned and running rows out and disables their boxes", () => {
    renderRuns([
      run({
        run_id: "O-pinned",
        title: "Pinned orch",
        tier: "orchestrator",
        pinned: true,
      }),
      run({
        run_id: "O-running",
        title: "Running orch",
        tier: "orchestrator",
        status: "running",
        effective_status: "running",
      }),
      run({ run_id: "O-normal", title: "Normal orch", tier: "orchestrator" }),
    ]);
    fireEvent.click(screen.getByRole("button", { name: "Select" }));

    const pinned = screen.getByRole("checkbox", {
      name: "Select Pinned orch",
    }) as HTMLInputElement;
    const running = screen.getByRole("checkbox", {
      name: "Select Running orch",
    }) as HTMLInputElement;
    expect(pinned.disabled).toBe(true);
    expect(running.disabled).toBe(true);

    fireEvent.click(screen.getByRole("checkbox", { name: "Select all" }));
    expect(pinned.checked).toBe(false);
    expect(running.checked).toBe(false);
    expect(
      (
        screen.getByRole("checkbox", {
          name: "Select Normal orch",
        }) as HTMLInputElement
      ).checked
    ).toBe(true);
    expect(screen.getByText("1 selected")).toBeTruthy();
  });

  it("shows a Claude Code badge on an outside trash item", async () => {
    vi.mocked(listTrash).mockResolvedValue([
      {
        run_id: "cc-1111",
        title: "outside session",
        kind: "external",
        deleted_at: "2026-10-22T10:00:00Z",
      },
    ]);
    renderRuns(RUNS);
    fireEvent.click(screen.getByRole("tab", { name: "Trash" }));
    expect(await screen.findByText("outside session")).toBeTruthy();
    expect(screen.getByText("Claude Code")).toBeTruthy();
  });
});
