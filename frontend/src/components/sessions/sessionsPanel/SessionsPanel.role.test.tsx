// @vitest-environment jsdom
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { render } from "@/testing/render";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type {
  ConnectionInfo,
  RunSummary,
} from "@/globals/ts/types/ResInterfaces";
import { createSession } from "@/api/SessionsApi";
import SessionsPanel from "./SessionsPanel";
import { makeRun } from "@/testing/runs";

vi.mock("@/api/SessionsApi", () => ({
  createSession: vi.fn(),
}));

const mockedCreate = vi.mocked(createSession);

const CLAUDE: ConnectionInfo = {
  id: "claude-pro",
  label: "Claude Pro",
  harness: "claude-code",
  harness_label: "Claude Code",
  models: ["opus", "sonnet", "haiku"],
  available: true,
  reason: null,
};

function run(
  overrides: Partial<RunSummary> & Pick<RunSummary, "run_id">
): RunSummary {
  return makeRun({
    task: overrides.run_id,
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
    ...overrides,
  });
}

function renderPanel(
  props: Partial<React.ComponentProps<typeof SessionsPanel>> = {}
) {
  return render(
    <SessionsPanel
      runs={[]}
      loading={false}
      fetchedAt={Date.now()}
      selectedId={null}
      onSelectRun={vi.fn()}
      error={null}
      connections={[CLAUDE]}
      connectionsLoading={false}
      connectionsError={null}
      onSessionCreated={vi.fn()}
      {...props}
    />
  );
}

beforeEach(() => {
  window.localStorage.clear();
  mockedCreate.mockReset();
});

afterEach(() => {
  cleanup();
});

describe("SessionsPanel new session", () => {
  it("is just a button that opens the new session form", () => {
    const onNewSession = vi.fn();
    renderPanel({ onNewSession });

    expect(document.querySelectorAll(".new-session select")).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: /New session/ }));

    expect(onNewSession).toHaveBeenCalledTimes(1);
    expect(mockedCreate).not.toHaveBeenCalled();
  });
});

describe("SessionsPanel subagents", () => {
  const runs = [
    run({
      run_id: "S-1",
      title: "Orchestrator",
      tier: "orchestrator",
      subagents: [
        {
          tool_use_id: "tu-1",
          name: "Explore",
          description: "find usages",
          status: "running",
          started_seq: 3,
        },
      ],
    }),
  ];

  it("does not render subagent rows or collapse carets", () => {
    renderPanel({ runs });
    expect(screen.getByText("Orchestrator")).toBeTruthy();
    expect(screen.queryByText("Explore")).toBeNull();
    expect(
      screen.queryByRole("button", { name: "Collapse Orchestrator" })
    ).toBeNull();
  });
});
