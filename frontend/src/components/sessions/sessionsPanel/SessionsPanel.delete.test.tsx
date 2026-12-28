// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { render } from "@/testing/render";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import { archiveSession, deleteSession, pinSession } from "@/api/SessionsApi";
import { ApiError } from "@/api/config/apiClient";
import { showErrorToast } from "@/utils/feedback/ToastUtils";
import SessionsPanel from "./SessionsPanel";
import { makeRun } from "@/testing/runs";

// The sidebar sections age by the clock: the fixtures are from 2026-10-20.
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-10-20T10:05:00Z"));
});
afterEach(() => {
  vi.useRealTimers();
});

vi.mock("@/utils/feedback/ToastUtils", () => ({
  showErrorToast: vi.fn(),
  showWarnToast: vi.fn(),
}));
vi.mock("@/api/SessionsApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/api/SessionsApi")>()),
  pinSession: vi.fn(),
  deleteSession: vi
    .fn()
    .mockResolvedValue({ status: "trashed", session_id: "x" }),
  listTrash: vi.fn().mockResolvedValue([]),
  archiveSession: vi.fn(),
  restoreTrashed: vi
    .fn()
    .mockResolvedValue({ status: "restored", session_id: "x" }),
  emptyTrash: vi.fn().mockResolvedValue({ deleted: 1 }),
}));

function session(
  id: string,
  title: string,
  extra: Partial<RunSummary> = {}
): RunSummary {
  return makeRun({
    run_id: id,
    task: "session",
    title,
    kind: "session",
    tier: "orchestrator",
    connection: "claude-pro",
    model: "claude-sonnet-5-5",
    cwd: "/workspace",
    status: "done",
    started_at: "2026-10-20T10:00:00Z",
    repo: null,
    branch: null,
    pid: null,
    ended_at: "2026-10-20T10:05:00Z",
    parent: null,
    effective_status: "done",
    elapsed_s: 10,
    now: null,
    cost_usd: null,
    num_turns: null,
    ...extra,
  });
}

function renderPanel(runs: RunSummary[], onDeleted = vi.fn()) {
  render(
    <SessionsPanel
      runs={runs}
      loading={false}
      fetchedAt={Date.now()}
      selectedId={null}
      onSelectRun={vi.fn()}
      error={null}
      connections={[]}
      connectionsLoading={false}
      connectionsError={null}
      onSessionCreated={vi.fn()}
      onRefreshRuns={vi.fn()}
      onDeleted={onDeleted}
    />
  );
  return onDeleted;
}

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("deleting sessions", () => {
  it("deletes one session from its menu after a confirmation", async () => {
    const onDeleted = renderPanel([session("S-1", "a che punto siamo")]);

    fireEvent.click(
      screen.getByRole("button", { name: "Actions for a che punto siamo" })
    );
    fireEvent.click(await screen.findByRole("menuitem", { name: "Delete…" }));
    expect(
      await screen.findByText(/Project memory is not affected/)
    ).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));

    await waitFor(() => expect(deleteSession).toHaveBeenCalledWith("S-1"));
    expect(onDeleted).toHaveBeenCalledWith(["S-1"]);
  });

  it("does not offer delete for a pinned session", async () => {
    renderPanel([session("S-1", "keep me", { pinned: true })]);

    fireEvent.click(
      screen.getByRole("button", { name: "Actions for keep me" })
    );
    expect(await screen.findByRole("menuitem", { name: "Unpin" })).toBeTruthy();
    expect(screen.queryByRole("menuitem", { name: "Delete…" })).toBeNull();
  });
});

describe("a failing menu action", () => {
  it("shows one toast in the action's own words, not the server's text, and nothing inline", async () => {
    vi.mocked(pinSession).mockRejectedValue(
      new ApiError(500, "boom", { detail: "boom" })
    );
    const { container } = render(
      <SessionsPanel
        runs={[session("S-1", "mine")]}
        loading={false}
        fetchedAt={Date.now()}
        selectedId={null}
        onSelectRun={vi.fn()}
        error={null}
        connections={[]}
        connectionsLoading={false}
        connectionsError={null}
        onSessionCreated={vi.fn()}
      />
    );

    fireEvent.click(screen.getByRole("button", { name: "Actions for mine" }));
    fireEvent.click(
      await screen.findByRole("menuitem", {
        name: /Pin \(keep from deletion\)/,
      })
    );

    await waitFor(() => expect(showErrorToast).toHaveBeenCalledTimes(1));
    expect(vi.mocked(showErrorToast).mock.calls[0][0]).not.toContain("boom");
    expect(screen.queryByText(/boom/)).toBeNull();
    expect(container.querySelector(".panel-error, [role=alert]")).toBeNull();
  });

  it("says why a session in a turn is not archived", async () => {
    vi.mocked(archiveSession).mockRejectedValue(
      new ApiError(409, "in a turn", { detail: "in a turn" })
    );
    render(
      <SessionsPanel
        runs={[session("S-1", "mine")]}
        loading={false}
        fetchedAt={Date.now()}
        selectedId={null}
        onSelectRun={vi.fn()}
        error={null}
        connections={[]}
        connectionsLoading={false}
        connectionsError={null}
        onSessionCreated={vi.fn()}
      />
    );

    fireEvent.click(screen.getByRole("button", { name: "Actions for mine" }));
    fireEvent.click(await screen.findByRole("menuitem", { name: "Archive" }));

    await waitFor(() => expect(showErrorToast).toHaveBeenCalled());
    expect(vi.mocked(showErrorToast).mock.lastCall?.[0]).toContain(
      "archive it when it is done"
    );
  });
});
