// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import { followRun, getEvents } from "@/api/RunsApi";
import { textEvent } from "@/testing/events";
import EventStream from "./EventStream";
import { makeRun } from "@/testing/runs";

vi.mock("@/api/RunsApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/api/RunsApi")>()),
  followRun: vi.fn(() => () => undefined),
  getEvents: vi.fn(),
}));

const SUMMARY: RunSummary = makeRun({
  run_id: "cc-1",
  task: "terminal session",
  kind: "external",
  connection: "claude-pro",
  model: "opus",
  cwd: "/workspace",
  status: "running",
  started_at: "2026-10-20T10:00:00Z",
  repo: null,
  branch: null,
  pid: null,
  ended_at: null,
  parent: null,
  effective_status: "running",
  elapsed_s: 5,
  now: null,
  cost_usd: null,
  num_turns: null,
});

beforeEach(() => {
  vi.mocked(followRun).mockClear();
});

afterEach(() => {
  cleanup();
});

describe("EventStream messages", () => {
  it("renders assistant text as Markdown and user text as a bubble", async () => {
    vi.mocked(getEvents).mockResolvedValue([
      textEvent(1, "first prompt", "user"),
      textEvent(2, "what is **in** the table?", "user"),
      textEvent(3, "## Result\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n- item"),
    ]);

    const { container } = render(
      <EventStream
        runId="cc-1"
        summary={SUMMARY}
        runs={[SUMMARY]}
        onOpenRun={vi.fn()}
        onEventCount={vi.fn()}
      />
    );

    expect(await screen.findByRole("heading", { name: "Result" })).toBeTruthy();
    expect(container.querySelector(".md table")).not.toBeNull();
    expect(container.querySelector(".md li")?.textContent).toBe("item");
    expect(container.querySelector(".msg-u")?.textContent).toContain(
      "what is **in** the table?"
    );
  });

  it("shows a one-line Thought note instead of an expandable thinking block", async () => {
    vi.mocked(getEvents).mockResolvedValue([
      textEvent(1, "private reasoning", "thinking", {
        ts: "2026-10-20T10:00:00Z",
      }),
      textEvent(2, "answer", "assistant", { ts: "2026-10-20T10:00:05Z" }),
    ]);

    const { container } = render(
      <EventStream
        runId="cc-1"
        summary={SUMMARY}
        runs={[SUMMARY]}
        onOpenRun={vi.fn()}
        onEventCount={vi.fn()}
      />
    );

    expect(await screen.findByText("Thought for 5s")).toBeTruthy();
    expect(screen.queryByText("private reasoning")).toBeNull();
    expect(container.querySelector("details")).toBeNull();
  });
});

describe("EventStream activity", () => {
  it("shows the thinking line while the run is running and hides it when finished", async () => {
    vi.mocked(getEvents).mockResolvedValue([textEvent(1, "go", "user")]);
    const { rerender } = render(
      <EventStream
        runId="cc-1"
        summary={SUMMARY}
        runs={[SUMMARY]}
        onOpenRun={vi.fn()}
        onEventCount={vi.fn()}
      />
    );
    expect(await screen.findByText("Thinking…")).toBeTruthy();

    const done = {
      ...SUMMARY,
      status: "done",
      effective_status: "done" as const,
    };
    rerender(
      <EventStream
        runId="cc-1"
        summary={done}
        runs={[done]}
        onOpenRun={vi.fn()}
        onEventCount={vi.fn()}
      />
    );
    expect(screen.queryByText("Thinking…")).toBeNull();
  });
});
