// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ConnectionInfo } from "@/globals/ts/types/ResInterfaces";
import {
  announceHarnessUpdates,
  runHarnessUpdate,
} from "@/services/HarnessUpdatesService";
import { fetchHarnessUpdates, updateHarness } from "@/services/SessionsService";
import { showInfoToast } from "@/utils/feedback/ToastUtils";

vi.mock("@/services/SessionsService", () => ({
  fetchHarnessUpdates: vi.fn(),
  updateHarness: vi.fn(),
}));

vi.mock("@/utils/feedback/ToastUtils", () => ({
  showInfoToast: vi.fn(),
}));

const mockedRows = vi.mocked(fetchHarnessUpdates);
const mockedUpdate = vi.mocked(updateHarness);
const mockedToast = vi.mocked(showInfoToast);

const CONNECTION: ConnectionInfo = {
  id: "opencode-main",
  label: "OpenCode",
  harness: "opencode",
  harness_label: "OpenCode",
  models: ["a/b"],
  available: true,
  reason: null,
};

const UPDATE = {
  harness: "opencode",
  label: "OpenCode",
  installed: "1.2.3",
  latest: "1.4.0",
  available: true,
  method: "npm" as const,
  command: ["npm", "install", "-g", "opencode-ai@latest"],
  checked_at: "2026-12-05T10:00:00Z",
  status: "idle" as const,
  exit_code: null,
  log_path: null,
};

beforeEach(() => {
  localStorage.clear();
  mockedRows.mockReset();
  mockedUpdate.mockReset();
  mockedToast.mockClear();
});

describe("announceHarnessUpdates", () => {
  it("toasts a new CLI version once, with an action that opens its connection", async () => {
    mockedRows.mockResolvedValue([UPDATE]);
    const open = vi.fn();

    await announceHarnessUpdates([CONNECTION], open);

    expect(mockedToast).toHaveBeenCalledTimes(1);
    const [text, action] = mockedToast.mock.calls[0];
    expect(text).toContain("OpenCode");
    expect(text).toContain("1.4.0");
    action?.onAction();
    expect(open).toHaveBeenCalledWith("opencode-main");

    // The same version does not toast again on the next load.
    await announceHarnessUpdates([CONNECTION], open);
    expect(mockedToast).toHaveBeenCalledTimes(1);

    // A newer one does.
    mockedRows.mockResolvedValue([{ ...UPDATE, latest: "1.5.0" }]);
    await announceHarnessUpdates([CONNECTION], open);
    expect(mockedToast).toHaveBeenCalledTimes(2);
  });

  it("says nothing for a harness the user has no connection for", async () => {
    mockedRows.mockResolvedValue([
      { ...UPDATE, harness: "codex", label: "Codex" },
    ]);

    await announceHarnessUpdates([CONNECTION], vi.fn());

    expect(mockedToast).not.toHaveBeenCalled();
  });
});

describe("runHarnessUpdate", () => {
  it("follows the results until the update is no longer running", async () => {
    vi.useFakeTimers();
    try {
      mockedUpdate.mockResolvedValue({ ...UPDATE, status: "running" });
      mockedRows
        .mockResolvedValueOnce([{ ...UPDATE, status: "running" }])
        .mockResolvedValueOnce([
          { ...UPDATE, available: false, status: "done" },
        ]);

      const pending = runHarnessUpdate("opencode");
      await vi.advanceTimersByTimeAsync(2_000);
      const row = await pending;

      expect(row.status).toBe("done");
      expect(mockedUpdate).toHaveBeenCalledWith("opencode");
      expect(mockedRows).toHaveBeenCalledTimes(2);
    } finally {
      vi.useRealTimers();
    }
  });

  it("stops asking when the modal closes", async () => {
    vi.useFakeTimers();
    try {
      const controller = new AbortController();
      mockedUpdate.mockResolvedValue({ ...UPDATE, status: "running" });
      mockedRows.mockResolvedValue([{ ...UPDATE, status: "running" }]);

      const pending = runHarnessUpdate("opencode", controller.signal);
      await vi.advanceTimersByTimeAsync(1_000);
      expect(mockedRows).toHaveBeenCalledTimes(1);

      controller.abort();
      await vi.advanceTimersByTimeAsync(10_000);
      const row = await pending;

      // The run is not stopped: the last answer is returned, and no further read is made.
      expect(row.status).toBe("running");
      expect(mockedRows).toHaveBeenCalledTimes(1);
    } finally {
      vi.useRealTimers();
    }
  });
});
