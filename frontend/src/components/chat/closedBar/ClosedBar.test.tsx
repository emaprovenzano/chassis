// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/api/config/apiClient";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import { reopenSession } from "@/api/SessionsApi";
import { showErrorToast } from "@/utils/feedback/ToastUtils";
import ClosedBar from "./ClosedBar";
import { makeRun } from "@/testing/runs";

vi.mock("@/api/SessionsApi", () => ({ reopenSession: vi.fn() }));
vi.mock("@/utils/feedback/ToastUtils", () => ({
  showErrorToast: vi.fn(),
  showWarnToast: vi.fn(),
  showSuccessToast: vi.fn(),
}));

const mockedReopen = vi.mocked(reopenSession);

function reopened(): RunSummary {
  return makeRun({
    run_id: "S-1",
    task: "session",
    kind: "session",
    connection: "claude-pro",
    model: "opus",
    cwd: "/workspace",
    status: "idle",
    started_at: "2026-10-20T10:00:00Z",
    repo: null,
    branch: null,
    pid: null,
    ended_at: null,
    parent: null,
    effective_status: "idle",
    elapsed_s: 0,
    now: null,
    cost_usd: null,
    num_turns: null,
    live: true,
  });
}

beforeEach(() => {
  mockedReopen.mockReset();
});

afterEach(() => {
  cleanup();
});

describe("ClosedBar", () => {
  it("reopens the session and reports the new summary", async () => {
    const next = reopened();
    mockedReopen.mockResolvedValueOnce(next);
    const onReopened = vi.fn();
    render(<ClosedBar sessionId="S-1" onReopened={onReopened} />);

    expect(screen.getByText(/Session closed/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Reopen" }));

    await waitFor(() => expect(mockedReopen).toHaveBeenCalledWith("S-1", {}));
    await waitFor(() => expect(onReopened).toHaveBeenCalledWith(next));
  });

  it("asks before taking over a live external session and retries with takeover", async () => {
    mockedReopen
      .mockRejectedValueOnce(
        new ApiError(409, "external_session_live", {
          detail: "external_session_live",
          pid: 4242,
        })
      )
      .mockResolvedValueOnce(reopened());
    const onReopened = vi.fn();
    render(<ClosedBar sessionId="S-1" onReopened={onReopened} />);

    fireEvent.click(screen.getByRole("button", { name: "Reopen" }));
    const dialog = await screen.findByRole("alertdialog", {
      name: "Session open in another window",
    });
    expect(dialog.textContent).toContain("(pid 4242)");

    fireEvent.click(screen.getByRole("button", { name: "Close and continue" }));
    await waitFor(() => expect(onReopened).toHaveBeenCalled());
    expect(mockedReopen).toHaveBeenCalledTimes(2);
    expect(mockedReopen.mock.calls[1][1]).toEqual({ takeover: true });
  });

  it("stays closed and explains a still-running external session", async () => {
    mockedReopen
      .mockRejectedValueOnce(
        new ApiError(409, "external_session_live", {
          detail: "external_session_live",
          pid: 7,
        })
      )
      .mockRejectedValueOnce(
        new ApiError(409, "external_session_still_running", {
          detail: "external_session_still_running",
          pid: 7,
        })
      );
    const onReopened = vi.fn();
    render(<ClosedBar sessionId="S-1" onReopened={onReopened} />);

    fireEvent.click(screen.getByRole("button", { name: "Reopen" }));
    await screen.findByRole("alertdialog");
    fireEvent.click(screen.getByRole("button", { name: "Close and continue" }));

    await waitFor(() =>
      expect(showErrorToast).toHaveBeenCalledWith(
        expect.stringMatching(/pid 7.*still running/)
      )
    );
    expect(onReopened).not.toHaveBeenCalled();
  });

  it("offers Resume from here for a session with no engine and resumes only on click", async () => {
    const next = reopened();
    let finish: (run: RunSummary) => void = () => undefined;
    mockedReopen.mockReturnValueOnce(
      new Promise((resolve) => {
        finish = resolve;
      })
    );
    const onReopened = vi.fn();
    render(
      <ClosedBar sessionId="S-1" onReopened={onReopened} inactive interrupted />
    );

    expect(screen.getByText(/Session not active/)).toBeTruthy();
    expect(screen.getByText("It was interrupted during a turn.")).toBeTruthy();
    expect(mockedReopen).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Resume from here" }));
    expect(onReopened).not.toHaveBeenCalled(); // the composer comes back only on success
    finish(next);
    await waitFor(() => expect(onReopened).toHaveBeenCalledWith(next));
  });

  it("says nothing about an interruption when there was none", () => {
    render(<ClosedBar sessionId="S-1" onReopened={vi.fn()} inactive />);

    expect(screen.queryByText(/interrupted/)).toBeNull();
  });
});
