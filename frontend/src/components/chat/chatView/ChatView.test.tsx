// @vitest-environment jsdom
import { act } from "react";
import {
  cleanup,
  fireEvent,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { render } from "@/testing/render";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type {
  ChassisEvent,
  SessionFollowHandlers,
} from "@/globals/ts/types/DataInterfaces";
import type {
  ConnectionInfo,
  RunSummary,
} from "@/globals/ts/types/ResInterfaces";
import { getEvents } from "@/api/RunsApi";
import {
  followSession,
  getSessionHistory,
  updateSessionTitle,
} from "@/api/SessionsApi";
import {
  makeEvent,
  permissionRequestEvent,
  permissionResolvedEvent,
  textEvent,
  toolCallEvent,
  toolProgressEvent,
  turnEndEvent,
} from "@/testing/events";
import { ReposProvider } from "@/contexts/ReposContext";
import { ModelLabelsProvider } from "@/contexts/ModelLabelsContext";
import { StartingSessionProvider } from "@/contexts/StartingSessionContext";
import ChatView from "./ChatView";
import { makeRun } from "@/testing/runs";
import { OPENCODE_LIVE_SUMMARY } from "@/testing/liveSummary";

vi.mock("@/api/RunsApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/api/RunsApi")>()),
  getEvents: vi.fn(),
}));
vi.mock("@/api/SessionsApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/api/SessionsApi")>()),
  followSession: vi.fn(),
  getSessionHistory: vi.fn(),
  resolveApproval: vi.fn(),
  closeSession: vi.fn(),
  updateSessionTitle: vi.fn(),
}));
vi.mock("@/api/ChannelsApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/api/ChannelsApi")>()),
  listChannelTargets: vi.fn(async () => []),
  fetchGateOutput: vi.fn(async () => ""),
}));

const mockedEvents = vi.mocked(getEvents);
const mockedHistory = vi.mocked(getSessionHistory);
const mockedFollow = vi.mocked(followSession);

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

function emptyHistory() {
  return { events: [], next_cursor: null, total_messages: 0 };
}

let handlers: SessionFollowHandlers | null = null;

beforeEach(() => {
  window.localStorage.clear();
  handlers = null;
  mockedEvents.mockReset().mockResolvedValue([]);
  mockedHistory.mockReset().mockResolvedValue(emptyHistory());
  mockedFollow.mockReset().mockImplementation((_id, next) => {
    handlers = next;
    return () => undefined;
  });
});

afterEach(() => {
  cleanup();
});

/** The live summary of a real run, sanitised: both background children done. */
function liveSummary(): RunSummary {
  return { ...OPENCODE_LIVE_SUMMARY, run_id: "S-1" };
}

describe("the session card's live summary", () => {
  it("reports every live summary to the workbench, the one with the children done too", () => {
    const onSummary = vi.fn();
    render(
      <ReposProvider value={[]}>
        <ChatView
          run={summary()}
          runs={[summary()]}
          onOpenRun={vi.fn()}
          onSessionClosed={vi.fn()}
          onSummary={onSummary}
        />
      </ReposProvider>
    );

    const live = liveSummary();
    act(() => handlers?.onSummary?.(live));

    expect(onSummary).toHaveBeenCalledWith(live);
  });
});

describe("a session that is starting", () => {
  const START = {
    runId: "S-1",
    text: "count the files",
    agent: "Claude Pro",
    connection: "claude-pro",
    stage: "waiting" as const,
  };
  const aside = (
    <aside className="session-card session-card--docked">card</aside>
  );

  function renderStarting(value: (typeof START & { done?: boolean }) | null) {
    return (
      <ReposProvider value={[]}>
        <StartingSessionProvider value={value}>
          <ChatView
            run={summary()}
            runs={[summary()]}
            onOpenRun={vi.fn()}
            onSessionClosed={vi.fn()}
            aside={aside}
          />
        </StartingSessionProvider>
      </ReposProvider>
    );
  }

  it("keeps the chat's skeleton and the docked card, with the starting content in the thread", () => {
    const { container } = render(renderStarting(START));

    expect(
      container.querySelector(
        ".chat-split .chat-main .chat-body .scroll .thread.chat-thread .msg-u"
      )?.textContent
    ).toContain("count the files");
    expect(
      container.querySelector(".chat-split > .session-card--docked")
    ).not.toBeNull();
    // The composer gives way to the stages.
    expect(container.querySelector(".comp")).toBeNull();
  });

  it("keeps the start message after the handover, until the run's first event", async () => {
    const { container, rerender } = render(renderStarting(START));

    rerender(renderStarting({ ...START, done: true }));

    expect(
      container.querySelector(".thread.chat-thread .msg-u")?.textContent
    ).toContain("count the files");
    expect(container.querySelector(".comp")).not.toBeNull();

    act(() => handlers?.onEvents?.([textEvent(3, "the answer")]));

    await waitFor(() =>
      expect(container.querySelector(".thread.chat-thread .msg-u")).toBeNull()
    );
    expect(await screen.findByText("the answer")).toBeTruthy();
  });
});

function renderChat(
  run: RunSummary = summary(),
  connections?: ConnectionInfo[]
) {
  return render(
    <ReposProvider
      value={[
        { path: ".", branch: "main", default_branch: "main", dirty: true },
      ]}
    >
      <ChatView
        run={run}
        runs={[run]}
        connections={connections}
        onOpenRun={vi.fn()}
        onSessionClosed={vi.fn()}
      />
    </ReposProvider>
  );
}

describe("earlier history", () => {
  it("loads the newest 20 messages, then pages backwards without a link", async () => {
    mockedHistory
      .mockResolvedValueOnce({
        events: [textEvent(-2, "earlier message", "user")],
        next_cursor: "cursor-1",
        total_messages: 40,
      })
      .mockResolvedValueOnce({
        events: [textEvent(-4, "much older message", "user")],
        next_cursor: null,
        total_messages: 40,
      });

    renderChat();

    expect(await screen.findByText("earlier message")).toBeTruthy();
    expect(screen.getByText(/Continued from terminal/)).toBeTruthy();
    expect(mockedHistory).toHaveBeenCalledWith("S-1");

    fireEvent.click(
      screen.getByRole("button", { name: "Load 20 earlier messages" })
    );
    expect(await screen.findByText("much older message")).toBeTruthy();
    expect(mockedHistory).toHaveBeenLastCalledWith("S-1", "cursor-1");
    await waitFor(() =>
      expect(
        screen.queryByRole("button", { name: "Load 20 earlier messages" })
      ).toBeNull()
    );
    expect(screen.queryByText("Earlier history")).toBeNull();
  });
});

describe("thread content", () => {
  it("never shows thinking text; a finished thought leaves a one-line note", async () => {
    mockedEvents.mockResolvedValue([
      textEvent(1, "secret reasoning", "thinking", {
        ts: "2026-10-20T10:00:00Z",
      }),
      textEvent(2, "visible answer", "assistant", {
        ts: "2026-10-20T10:00:12Z",
      }),
    ]);

    const { container } = renderChat();

    expect(await screen.findByText("visible answer")).toBeTruthy();
    expect(screen.queryByText("secret reasoning")).toBeNull();
    expect(screen.getByText("Thought for 12s")).toBeTruthy();
    expect(container.querySelector("details")).toBeNull();
  });

  it("shows no thought note while the thinking is the latest thing", async () => {
    mockedEvents.mockResolvedValue([textEvent(1, "still going", "thinking")]);

    renderChat(summary({ status: "running", effective_status: "running" }));

    expect(await screen.findByText("Thinking…")).toBeTruthy();
    expect(screen.queryByText(/^Thought/)).toBeNull();
  });

  it("shows the author header only when the model changed since the previous turn", async () => {
    const init = (seq: number, model: string): ChassisEvent => ({
      ...textEvent(seq, ""),
      type: "init",
      update: null,
      init: { model },
    });
    mockedEvents.mockResolvedValue([
      init(0, "sonnet"),
      textEvent(1, "go", "user"),
      textEvent(2, "first answer"),
      turnEndEvent(3),
      textEvent(4, "again", "user"),
      textEvent(5, "same model answer"),
      turnEndEvent(6),
      init(7, "opus"),
      textEvent(8, "switch", "user"),
      textEvent(9, "new model answer"),
      turnEndEvent(10),
    ]);

    const { container } = renderChat();

    await screen.findByText("new model answer");
    const headers = Array.from(container.querySelectorAll(".msg-a .who"));
    expect(headers).toHaveLength(1);
    expect(headers[0].closest(".msg-a")?.textContent).toContain(
      "new model answer"
    );
    // the other answers say their model on hover instead
    expect(screen.getAllByText("sonnet")).toHaveLength(2);
  });

  it("names the model under the answer as the badge does", async () => {
    mockedEvents.mockResolvedValue([
      textEvent(1, "go", "user"),
      textEvent(2, "the answer", "assistant", {
        ts: "2026-10-20T10:00:12Z",
      }),
    ]);

    render(
      <ModelLabelsProvider value={{ "claude-pro": { opus: "Opus 5.5" } }}>
        <ReposProvider value={[]}>
          <ChatView
            run={summary()}
            runs={[summary()]}
            onOpenRun={vi.fn()}
            onSessionClosed={vi.fn()}
          />
        </ReposProvider>
      </ModelLabelsProvider>
    );

    expect(await screen.findByText(/Opus 5\.5 · /)).toBeTruthy();
    expect(screen.queryByText(/^opus · /)).toBeNull();
  });
});

describe("folded turn", () => {
  const ts = (second: number) =>
    `2026-11-17T10:00:${String(second).padStart(2, "0")}Z`;

  it("folds the work of a finished turn into one row and keeps the last answer", async () => {
    mockedEvents.mockResolvedValue([
      textEvent(1, "go", "user", { ts: ts(0) }),
      textEvent(2, "let me look", "assistant", { ts: ts(1) }),
      toolCallEvent(
        3,
        "t1",
        "Bash",
        { command: "ls" },
        { kind: "execute", ts: ts(2) }
      ),
      toolProgressEvent(4, "t1", "completed", { ts: ts(5) }),
      textEvent(5, "all done", "assistant", { ts: ts(9) }),
      { ...turnEndEvent(6), ts: ts(12) },
    ]);

    renderChat();

    await screen.findByText("all done");
    expect(screen.queryByText("let me look")).toBeNull();
    const row = screen.getByRole("button", { name: "Worked for 12s · 1 tool" });
    expect(row.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(row);
    expect(screen.getByText("let me look")).toBeTruthy();
  });

  it("keeps a failed tool outside the fold", async () => {
    mockedEvents.mockResolvedValue([
      textEvent(1, "go", "user"),
      toolCallEvent(2, "t1", "Bash", { command: "false" }, { kind: "execute" }),
      toolProgressEvent(3, "t1", "failed"),
      textEvent(4, "it failed"),
      turnEndEvent(5),
    ]);

    const { container } = renderChat();

    await screen.findByText("it failed");
    expect(container.querySelector('[data-tool-use-id="t1"]')).not.toBeNull();
  });

  it("shows the row open while the turn runs", async () => {
    mockedEvents.mockResolvedValue([
      textEvent(1, "go", "user", { ts: ts(0) }),
      toolCallEvent(
        2,
        "t1",
        "Bash",
        { command: "ls" },
        { kind: "execute", ts: ts(1) }
      ),
      toolProgressEvent(3, "t1", "completed", { ts: ts(48) }),
    ]);

    renderChat(summary({ status: "running", effective_status: "running" }));

    const row = await screen.findByRole("button", { name: "Working for 48s" });
    expect(row.getAttribute("aria-expanded")).toBe("true");
  });
});

describe("activity line", () => {
  it("thinks, then runs a tool, then disappears at the turn end", async () => {
    mockedEvents.mockResolvedValue([]);
    renderChat(summary({ status: "running", effective_status: "running" }));

    expect(await screen.findByText("Thinking…")).toBeTruthy();

    act(() => {
      handlers?.onEvents?.([
        toolCallEvent(
          90,
          "t1",
          "Bash",
          { command: "uv run pytest -q" },
          { kind: "execute" }
        ),
      ]);
    });
    expect(
      await screen.findByText("Running Bash: uv run pytest -q…")
    ).toBeTruthy();

    act(() => {
      handlers?.onEvents?.([turnEndEvent(99)]);
    });
    expect(screen.queryByText("Running Bash: uv run pytest -q…")).toBeNull();
    expect(screen.queryByText("Thinking…")).toBeNull();
  });

  it("waits for an approval when one is pending", async () => {
    renderChat(summary({ status: "running", effective_status: "running" }));

    act(() => {
      handlers?.onSnapshot?.({
        type: "snapshot",
        summary: summary({
          status: "waiting_approval",
          effective_status: "waiting_approval",
        }),
        events: [],
        approvals: [
          {
            approval_id: "ap-1",
            tool_name: "Bash",
            input: { command: "rm -rf build" },
            tool_use_id: "t1",
            created_at: "2026-10-20T10:00:00Z",
          },
        ],
      });
    });

    expect(await screen.findByText("Waiting for your approval")).toBeTruthy();
  });
});

describe("closed sessions", () => {
  it("keeps the recap and replaces the composer with the reopen bar", async () => {
    renderChat(
      summary({
        status: "done",
        effective_status: "done",
        cost_usd: 0.05,
        num_turns: 4,
        context_tokens: 408_000,
        context_window: 1_000_000,
      })
    );

    // the header is the title and the model; cost, turns and context moved out of it
    expect(screen.queryByText("est. $0.05")).toBeNull();
    expect(screen.queryByText("4 turns")).toBeNull();
    expect(screen.getByText(/Session closed/)).toBeTruthy();
    expect(screen.queryByLabelText("Message")).toBeNull();
  });
});

describe("sessions without an engine", () => {
  it("replaces the composer with Resume from here after a restart", () => {
    renderChat(summary({ status: "idle", live: false, interrupted: true }));

    expect(
      screen.getByRole("button", { name: "Resume from here" })
    ).toBeTruthy();
    expect(screen.getByText("It was interrupted during a turn.")).toBeTruthy();
    expect(screen.queryByLabelText("Message")).toBeNull();
  });

  it("keeps the composer for a live session", () => {
    renderChat(summary({ status: "idle", live: true }));

    expect(screen.getByLabelText("Message")).toBeTruthy();
  });
});

describe("markdown export", () => {
  function downloads() {
    const created: Blob[] = [];
    const urlApi = URL as unknown as {
      createObjectURL: (blob: Blob) => string;
      revokeObjectURL: (url: string) => void;
    };
    urlApi.createObjectURL = (blob) => {
      created.push(blob);
      return "blob:x";
    };
    urlApi.revokeObjectURL = () => undefined;
    const click = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(() => undefined);
    return { created, click };
  }

  it("exports the last answer from the icon under it", async () => {
    mockedEvents.mockResolvedValue([
      textEvent(1, "question", "user"),
      textEvent(2, "the answer"),
    ]);
    const { created, click } = downloads();

    renderChat();
    await screen.findByText("the answer");
    fireEvent.click(
      screen.getByRole("button", { name: "Export answer (.md)" })
    );

    expect(click).toHaveBeenCalledTimes(1);
    expect(await created[0].text()).toBe("the answer\n");
    click.mockRestore();
  });

  it("exports questions and answers of the whole conversation", async () => {
    mockedEvents.mockResolvedValue([
      textEvent(1, "question", "user"),
      textEvent(2, "the answer"),
    ]);
    const { created, click } = downloads();

    renderChat();
    await screen.findByText("the answer");
    fireEvent.click(screen.getByRole("button", { name: "Session actions" }));
    fireEvent.click(
      screen.getByRole("menuitem", { name: /Export conversation/ })
    );

    const text = await created[0].text();
    expect(text).toContain("## You\n\nquestion");
    expect(text).toContain("## Assistant\n\nthe answer");
    click.mockRestore();
  });
});

describe("session menu: ids and terminal", () => {
  const connection = (over: Partial<ConnectionInfo>): ConnectionInfo => ({
    id: "claude-pro",
    label: "Claude Pro",
    harness: "claude-code",
    harness_label: "Claude Code",
    models: [],
    available: true,
    reason: null,
    ...over,
  });
  let written: string[];

  beforeEach(() => {
    written = [];
    Object.assign(navigator, {
      clipboard: {
        writeText: vi.fn((text: string) => {
          written.push(text);
          return Promise.resolve();
        }),
      },
    });
  });

  function choose(name: RegExp) {
    fireEvent.click(screen.getByRole("button", { name: "Session actions" }));
    fireEvent.click(screen.getByRole("menuitem", { name }));
  }

  it("copies the engine's session id", async () => {
    renderChat(summary({ engine_session_id: "abc-123" }), [connection({})]);

    choose(/Copy session id/);

    await waitFor(() => expect(written).toEqual(["abc-123"]));
  });

  it("copies the command the backend gives for continuing the session in a terminal", async () => {
    renderChat(
      summary({
        engine_session_id: "abc-123",
        resume_command: "cd /work/chassis && claude --resume abc-123",
      }),
      [connection({})]
    );

    choose(/Continue in a terminal/);

    await waitFor(() =>
      expect(written).toEqual(["cd /work/chassis && claude --resume abc-123"])
    );
  });

  it("offers nothing to continue in a terminal when the backend gives no command", () => {
    renderChat(
      summary({ engine_session_id: "abc-123", resume_command: null }),
      [connection({ endpoint: "https://api.deepseek.com/anthropic" })]
    );

    fireEvent.click(screen.getByRole("button", { name: "Session actions" }));

    expect(
      screen.getByRole("menuitem", { name: /Copy session id/ })
    ).toBeTruthy();
    expect(
      screen.queryByRole("menuitem", { name: /Continue in a terminal/ })
    ).toBeNull();
  });

  it("offers neither entry before the engine reported a session id", () => {
    renderChat(summary({ engine_session_id: null, resume_command: null }), [
      connection({}),
    ]);

    fireEvent.click(screen.getByRole("button", { name: "Session actions" }));

    expect(
      screen.queryByRole("menuitem", { name: /Copy session id/ })
    ).toBeNull();
    expect(
      screen.queryByRole("menuitem", { name: /Continue in a terminal/ })
    ).toBeNull();
  });
});

describe("session menu: the sidebar's entries", () => {
  it("lists the sidebar entries without Open, plus the header's own", () => {
    renderChat(summary({ engine_session_id: "abc-123" }));

    fireEvent.click(screen.getByRole("button", { name: "Session actions" }));
    const names = screen
      .getAllByRole("menuitem")
      .map((item) => item.textContent);

    expect(names).not.toContain("Open");
    expect(names).toEqual(
      expect.arrayContaining([
        "Rename",
        "Export conversation (.md)",
        "Copy session id",
        "Close",
      ])
    );
    expect(names.filter((name) => name === "Copy session id")).toHaveLength(1);
  });

  it("renames the session in the header with the sidebar's request", async () => {
    vi.mocked(updateSessionTitle).mockResolvedValue(summary());
    renderChat(summary({ title: "Old name" }));

    fireEvent.click(screen.getByRole("button", { name: "Session actions" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Rename" }));
    const input = screen.getByRole("textbox", { name: /Rename/ });
    fireEvent.change(input, { target: { value: "New name" } });
    fireEvent.keyDown(input, { key: "Enter" });

    await waitFor(() =>
      expect(updateSessionTitle).toHaveBeenCalledWith("S-1", "New name")
    );
    expect(screen.queryByRole("textbox", { name: /Rename/ })).toBeNull();
  });
});

describe("answer chunks", () => {
  const chunks = [textEvent(1, "Task **Go-"), textEvent(2, "live** now")];

  it("joins the token-sized chunks of a streamed message into one", async () => {
    mockedEvents.mockResolvedValue(
      chunks.map((event) => ({ ...event, source: "acp" as const }))
    );

    const { container } = renderChat(summary());

    await screen.findByText("Go-live");
    expect(container.querySelectorAll(".msg-a")).toHaveLength(1);
  });

  it("renders the whole messages of an old Claude log as they come", async () => {
    mockedEvents.mockResolvedValue(chunks);

    const { container } = renderChat(summary());

    await waitFor(() =>
      expect(container.querySelectorAll(".msg-a")).toHaveLength(2)
    );
  });
});

describe("one row per tool call", () => {
  const TOOL = toolCallEvent(
    1,
    "t1",
    "Bash",
    { command: "ls" },
    { kind: "execute" }
  );
  const DONE = toolProgressEvent(2, "t1", "completed");
  const REQUEST = permissionRequestEvent(4, "ap-1", {
    toolCallId: "t1",
    name: "Bash",
    rawInput: { command: "ls", description: "List the files" },
  });

  function rows(container: HTMLElement): number {
    return container.querySelectorAll('[data-tool-use-id="t1"]').length;
  }

  it("draws only the card while pending, then only the row once allowed", async () => {
    mockedEvents.mockResolvedValue([TOOL, DONE]);
    const { container } = renderChat(
      summary({ status: "running", effective_status: "running" })
    );
    await waitFor(() => expect(rows(container)).toBe(1));

    act(() => handlers?.onEvents?.([REQUEST]));

    expect(
      screen.getByRole("group", { name: /Approval needed for Bash/ })
    ).toBeTruthy();
    expect(container.querySelectorAll(".perm")).toHaveLength(1);
    expect(rows(container)).toBe(0);
    expect(container.querySelector(".perm-term")?.textContent).toBe("$ ls");
    expect(screen.queryByText("List the files")).toBeNull();

    act(() =>
      handlers?.onEvents?.([permissionResolvedEvent(5, "ap-1", "allow")])
    );

    expect(container.querySelectorAll(".perm")).toHaveLength(0);
    expect(rows(container)).toBe(1);
  });

  it("keeps one declined row after a denial", async () => {
    mockedEvents.mockResolvedValue([TOOL, DONE]);
    const { container } = renderChat(
      summary({ status: "running", effective_status: "running" })
    );
    await waitFor(() => expect(rows(container)).toBe(1));

    act(() => handlers?.onEvents?.([REQUEST]));
    act(() =>
      handlers?.onEvents?.([permissionResolvedEvent(5, "ap-1", "deny")])
    );

    expect(container.querySelectorAll(".perm")).toHaveLength(0);
    expect(rows(container)).toBe(1);
    expect(screen.getByText("Declined")).toBeTruthy();
  });
});

describe("the waiting draft dock", () => {
  function draft(seq: number, status: string): ChassisEvent {
    return makeEvent(seq, null, {
      type: "channel",
      channel: {
        kind: "draft",
        draft_id: "cd-1",
        message_id: 1,
        from: "S-1",
        from_title: "Orchestrator",
        target: { session: "S-2" },
        text: "please review",
        status,
      },
    });
  }

  it("holds the draft above the message box until Send answers it", async () => {
    mockedEvents.mockResolvedValue([draft(1, "draft")]);

    renderChat();
    const dock = await screen.findByRole("region", {
      name: "Drafts waiting",
    });

    expect(within(dock).getByRole("button", { name: "Send" })).toBeTruthy();
    expect(
      screen.getByText("Waiting: it is above the message box")
    ).toBeTruthy();

    act(() => handlers?.onEvents?.([draft(2, "pending")]));

    await waitFor(() =>
      expect(
        screen.queryByRole("region", { name: "Drafts waiting" })
      ).toBeNull()
    );
  });
});

describe("loading a session (scope 7)", () => {
  it("shows the skeleton, not the empty state, until the load settles", async () => {
    let resolve!: (value: never[]) => void;
    mockedEvents.mockReturnValue(
      new Promise((done) => {
        resolve = done as (value: never[]) => void;
      }) as ReturnType<typeof mockedEvents>
    );
    renderChat();

    expect(
      screen.getByRole("status", { name: "Loading the conversation…" })
    ).toBeTruthy();
    expect(
      screen.queryByText("Send a message to start this session.")
    ).toBeNull();

    await act(async () => {
      resolve([]);
    });
    expect(
      await screen.findByText("Send a message to start this session.")
    ).toBeTruthy();
    expect(
      screen.queryByRole("status", { name: "Loading the conversation…" })
    ).toBeNull();
  });
});
