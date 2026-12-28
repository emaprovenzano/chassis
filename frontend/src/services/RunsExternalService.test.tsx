// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { render } from "@/testing/render";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/api/config/apiClient";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import { resumeRun } from "@/api/RunsApi";
import { showErrorToast } from "@/utils/feedback/ToastUtils";
import RunView from "@/components/runs/runView/RunView";
import SessionsPanel from "@/components/sessions/sessionsPanel/SessionsPanel";
import { contextMenuItems } from "@/services/ContextMenuItemsService";
import { externalLabel, mergeResumed } from "./RunsExternalService";
import { makeRun } from "@/testing/runs";

vi.mock("@/utils/feedback/ToastUtils", () => ({
  showErrorToast: vi.fn(),
  showWarnToast: vi.fn(),
  showSuccessToast: vi.fn(),
}));

vi.mock("@/api/RunsApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/api/RunsApi")>()),
  resumeRun: vi.fn(),
  getEvents: vi.fn().mockResolvedValue([]),
  followRun: vi.fn().mockReturnValue(() => undefined),
}));

function make(overrides: Partial<RunSummary>): RunSummary {
  return makeRun({
    run_id: "cc-abc",
    task: "cc-abc",
    kind: "external",
    tier: "orchestrator",
    connection: "claude-pro",
    model: "claude-opus-4",
    cwd: "/workspace",
    status: "idle",
    started_at: "2026-10-20T10:00:00Z",
    repo: null,
    branch: null,
    pid: null,
    ended_at: null,
    parent: null,
    title: "Fix the parser",
    effective_status: "idle",
    elapsed_s: 65,
    now: null,
    cost_usd: null,
    num_turns: null,
    ...overrides,
  });
}

const EXTERNAL = make({});
const CHASSIS = make({
  run_id: "S-1",
  task: "S-1",
  kind: "session",
  title: "Resumed",
});

// The sidebar sections age by the clock: the fixtures are from 2026-10-20.
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-10-20T10:05:00Z"));
});

afterEach(() => {
  cleanup();
  vi.mocked(resumeRun).mockReset();
  vi.useRealTimers();
});

function renderPanel(runs: RunSummary[], onSessionCreated = vi.fn()) {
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
      onSessionCreated={onSessionCreated}
    />
  );
  return onSessionCreated;
}

function continueFromMenu() {
  fireEvent.contextMenu(document.querySelector(".list-row") as HTMLElement);
  fireEvent.click(
    screen.getByRole("menuitem", { name: "Continue in chassis" })
  );
}

describe("external rows", () => {
  it("renders badge, title and status", () => {
    renderPanel([
      make({ external_kind: "vscode" }),
      make({ run_id: "cc-2", status: "running", effective_status: "running" }),
    ]);
    // where it was opened is in the tooltip, not a badge
    expect(screen.getByTitle(/\(vscode\)/)).toBeTruthy();
    expect(screen.getByTitle(/\(terminal\)/)).toBeTruthy();
    expect(screen.getAllByText("Fix the parser")).toHaveLength(2);
    // the state is said in words: a running external works, an idle one with no pid is closed
    expect(screen.getByText("Closed")).toBeTruthy();
    expect(screen.getByText("Working")).toBeTruthy();
    expect(externalLabel(EXTERNAL)).toBe("terminal");
  });

  it("offers Continue in chassis only while not resumed", () => {
    expect(contextMenuItems(EXTERNAL).map((item) => item.label)).toContain(
      "Continue in chassis"
    );
    expect(
      contextMenuItems(make({ resumed_as: "S-1" })).map((item) => item.label)
    ).not.toContain("Continue in chassis");
  });
});

describe("external activity", () => {
  it("lists external sessions under Orchestrator until their idle time has passed", () => {
    renderPanel([
      make({ run_id: "cc-live", external_pid: 77 }),
      make({ run_id: "cc-dead", archived: true }),
    ]);
    const labels = Array.from(
      document.querySelectorAll(".section-label span:first-child")
    ).map((item) => item.textContent);
    expect(labels).toEqual(["Lead · 1", "Worker · 0", "Recent"]);
  });
});

describe("resumed_as merging", () => {
  it("hides the external run when its chassis session is listed", () => {
    const external = make({ resumed_as: "S-1" });
    expect(mergeResumed([external, CHASSIS])).toEqual([CHASSIS]);
    expect(mergeResumed([external])).toEqual([external]);
    renderPanel([external, CHASSIS]);
    expect(document.querySelectorAll(".list-row")).toHaveLength(1);
    expect(screen.getByText("Resumed")).toBeTruthy();
  });
});

describe("continue flow", () => {
  it("resumes an idle external directly", async () => {
    vi.mocked(resumeRun).mockResolvedValue(CHASSIS);
    const created = renderPanel([EXTERNAL]);
    continueFromMenu();
    await waitFor(() => expect(created).toHaveBeenCalledWith(CHASSIS));
    expect(resumeRun).toHaveBeenCalledTimes(1);
    expect(vi.mocked(resumeRun).mock.calls[0][1]).not.toHaveProperty(
      "takeover"
    );
    expect(screen.queryByRole("alertdialog")).toBeNull();
  });

  it("confirms on 409 live, then retries with takeover", async () => {
    vi.mocked(resumeRun)
      .mockRejectedValueOnce(
        new ApiError(409, "external_session_live", {
          detail: "external_session_live",
          pid: 4242,
        })
      )
      .mockResolvedValueOnce(CHASSIS);
    const created = renderPanel([EXTERNAL]);
    continueFromMenu();
    const dialog = await screen.findByRole("alertdialog", {
      name: "Session open in another window",
    });
    expect(dialog.textContent).toContain("(pid 4242)");
    fireEvent.click(screen.getByRole("button", { name: "Close and continue" }));
    await waitFor(() => expect(created).toHaveBeenCalledWith(CHASSIS));
    expect(vi.mocked(resumeRun).mock.calls[1][1]).toMatchObject({
      takeover: true,
    });
  });

  it("cancel does not retry", async () => {
    vi.mocked(resumeRun).mockRejectedValueOnce(
      new ApiError(409, "x", { detail: "external_session_live", pid: 7 })
    );
    renderPanel([EXTERNAL]);
    continueFromMenu();
    await screen.findByRole("alertdialog");
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(resumeRun).toHaveBeenCalledTimes(1);
  });

  it("shows the pid when the external session is still running", async () => {
    vi.mocked(resumeRun)
      .mockRejectedValueOnce(
        new ApiError(409, "x", { detail: "external_session_live", pid: 99 })
      )
      .mockRejectedValueOnce(
        new ApiError(409, "x", {
          detail: "external_session_still_running",
          pid: 99,
        })
      );
    const created = renderPanel([EXTERNAL]);
    continueFromMenu();
    await screen.findByRole("alertdialog");
    fireEvent.click(screen.getByRole("button", { name: "Close and continue" }));
    await waitFor(() =>
      expect(showErrorToast).toHaveBeenCalledWith(
        expect.stringMatching(/pid 99.*still running.*manually/)
      )
    );
    expect(created).not.toHaveBeenCalled();
  });
});

describe("external RunView", () => {
  it("is read-only with a banner and Continue here", async () => {
    vi.mocked(resumeRun).mockResolvedValue(CHASSIS);
    const onContinued = vi.fn();
    render(
      <RunView
        run={EXTERNAL}
        runs={[EXTERNAL]}
        onOpenRun={vi.fn()}
        onContinued={onContinued}
      />
    );
    expect(
      screen.getByText("Opened outside chassis", {
        selector: ".ext-banner span",
      })
    ).toBeTruthy();
    expect(screen.queryByRole("tab", { name: /Terminal/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Continue here" }));
    await waitFor(() => expect(onContinued).toHaveBeenCalledWith(CHASSIS));
  });
});
