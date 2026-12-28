// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import Composer from "./Composer";
import { makeRun } from "@/testing/runs";

vi.mock("@/api/SessionsApi", () => ({
  sendMessage: vi.fn(),
  interruptSession: vi.fn(),
  setPermissionMode: vi.fn(),
  setSessionEffort: vi.fn(),
}));

function summary(overrides: Partial<RunSummary> = {}): RunSummary {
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
    elapsed_s: 10,
    now: null,
    cost_usd: null,
    num_turns: null,
    permission_mode: "default",
    ...overrides,
  });
}

afterEach(() => {
  cleanup();
});

describe("Composer context meter", () => {
  it("shows ctx used / window when the backend reports it", () => {
    render(
      <Composer
        sessionId="S-1"
        summary={summary({ context_tokens: 48_000, context_window: 200_000 })}
      />
    );
    // the percentage is the readout; the numbers are in the tooltip
    expect(screen.getByText("24%")).toBeTruthy();
    expect(screen.getByRole("tooltip").textContent).toContain("ctx 48k / 200k");
  });

  it("uses the real 1M window", () => {
    render(
      <Composer
        sessionId="S-1"
        summary={summary({
          context_tokens: 408_000,
          context_window: 1_000_000,
        })}
      />
    );
    expect(screen.getByText("41%")).toBeTruthy();
    expect(screen.getByRole("tooltip").textContent).toContain("ctx 408k / 1M");
  });

  it("marks the danger tone from 90% and hides when unknown", () => {
    const { container, rerender } = render(
      <Composer
        sessionId="S-1"
        summary={summary({ context_tokens: 190_000, context_window: 200_000 })}
      />
    );
    expect(
      container.querySelector(".ctx-readout")?.getAttribute("data-tone")
    ).toBe("danger");
    rerender(<Composer sessionId="S-1" summary={summary()} />);
    expect(container.querySelector(".ctx-readout")).toBeNull();
  });

  it("draws a completion bar with the percentage, no info icon", () => {
    const { container } = render(
      <Composer
        sessionId="S-1"
        summary={summary({ context_tokens: 100_000, context_window: 200_000 })}
      />
    );
    const bar = container.querySelector(".ctx-readout .meter b") as HTMLElement;
    expect(bar.style.width).toBe("50%");
    expect(screen.getByText("50%")).toBeTruthy();
    expect(container.querySelector(".ctx-readout svg")).toBeNull();
  });
});
