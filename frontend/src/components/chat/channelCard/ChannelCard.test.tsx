// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type {
  ChannelEvent,
  GateResult,
} from "@/globals/ts/types/DataInterfaces";
import type { ConnectionInfo } from "@/globals/ts/types/ResInterfaces";
import { pickOption, selectText } from "@/testing/select";
import { ApiError } from "@/api/config/apiClient";
import { listChannelTargets } from "@/api/ChannelsApi";
import i18n from "@/libs/lang/i18n";
import { makeRun } from "@/testing/runs";
import ChannelCard from "./ChannelCard";
import DraftDock from "@/components/chat/draftDock/DraftDock";
import GateCard from "@/components/chat/gateCard/GateCard";

vi.mock("@/api/ChannelsApi", () => ({
  listChannelTargets: vi.fn(async () => [
    {
      id: "S-2",
      title: "Builder",
      kind: "worker",
      connection: "claude-pro",
      model: "sonnet",
      busy: false,
    },
  ]),
  fetchGateOutput: vi.fn(async () => "the full output"),
}));

afterEach(cleanup);

const CONNECTIONS: ConnectionInfo[] = [
  {
    id: "claude-pro",
    label: "Claude Pro",
    harness: "claude-code",
    harness_label: "Claude Code",
    models: ["sonnet", "opus"],
    default_model: "sonnet",
    available: true,
    reason: null,
  },
  {
    id: "opencode",
    label: "OpenCode",
    harness: "opencode",
    harness_label: "OpenCode",
    models: ["opencode-go/flash"],
    default_model: "opencode-go/flash",
    available: true,
    reason: null,
    efforts: { "opencode-go/flash": ["low", "high", "default"] },
  },
  {
    id: "effort-default",
    label: "Effort Default",
    harness: "claude-code",
    harness_label: "Claude Code",
    models: ["m1"],
    default_model: "m1",
    available: true,
    reason: null,
    default_effort: "high",
    efforts: { m1: ["low", "medium", "high"] },
  },
];

function handlers() {
  return {
    onConfirmDraft: vi.fn(async () => undefined),
    onCancelDraft: vi.fn(async () => undefined),
    onSendNow: vi.fn(async () => undefined),
    onEditMessage: vi.fn(async () => undefined),
    onDropMessage: vi.fn(async () => undefined),
    onOpenRun: vi.fn(),
  };
}

const DRAFT: ChannelEvent = {
  kind: "draft",
  draft_id: "cd-1",
  message_id: 1,
  from: "S-1",
  from_title: "Orchestrator",
  target: { session: "S-2" },
  text: "please review",
  status: "draft",
  created_at: "2026-10-27T10:00:00+00:00",
};

describe("ChannelCard", () => {
  it("sends the draft to the session in the target with Send", async () => {
    const spies = handlers();
    render(
      <ChannelCard
        item={DRAFT}
        docked
        currentSessionId="S-1"
        connections={CONNECTIONS}
        {...spies}
      />
    );
    await waitFor(() =>
      expect(screen.getByLabelText("Target").textContent).toContain("Builder")
    );
    fireEvent.change(screen.getByLabelText("Message"), {
      target: { value: "please review this" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() =>
      expect(spies.onConfirmDraft).toHaveBeenCalledWith(
        "cd-1",
        { session: "S-2" },
        "please review this"
      )
    );
  });

  it("picks a new target with provider, model and effort instead of a preset", async () => {
    const spies = handlers();
    render(
      <ChannelCard
        item={DRAFT}
        docked
        currentSessionId="S-1"
        connections={CONNECTIONS}
        {...spies}
      />
    );
    await waitFor(() =>
      expect(screen.getByLabelText("Target").textContent).toContain("Builder")
    );

    pickOption("Target", "New worker (spec in the message)");
    // the first connection and its first model
    expect(selectText("Connection")).toBe("Claude Pro");
    expect(selectText("Model")).toBe("sonnet");
    // another connection filters the models and takes its default
    pickOption("Connection", "OpenCode");
    // a label, not the slug with its provider prefix
    expect(selectText("Model")).toBe("flash");
    expect(selectText("Effort")).toBe("Low");
    pickOption("Effort", "High");

    fireEvent.change(screen.getByLabelText("Message"), {
      target: { value: "Implement S-00040 please" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() =>
      expect(spies.onConfirmDraft).toHaveBeenCalledWith(
        "cd-1",
        {
          new: {
            kind: "worker",
            connection: "opencode",
            model: "opencode-go/flash",
            effort: "high",
          },
        },
        "Implement S-00040 please"
      )
    );
  });

  it("shows a coded refusal at Send as its translated text", async () => {
    await i18n.changeLanguage("it");
    try {
      const spies = {
        ...handlers(),
        onConfirmDraft: vi.fn(async () => {
          throw new ApiError(400, "Antigravity", {
            detail: {
              code: "ANTIGRAVITY_RESTRICTED",
              params: { project: "p" },
              message: "Antigravity",
            },
          });
        }),
      };
      render(
        <ChannelCard
          item={DRAFT}
          docked
          currentSessionId="S-1"
          connections={CONNECTIONS}
          {...spies}
        />
      );
      fireEvent.click(screen.getByRole("button", { name: "Invia" }));

      await waitFor(() =>
        expect(screen.getByRole("alert").textContent).toBe(
          "Per usare Antigravity devi riconoscere il progetto come sicuro."
        )
      );
      expect(screen.queryByText("ANTIGRAVITY_RESTRICTED")).toBeNull();
      expect(screen.queryByText(/To use Antigravity/)).toBeNull();
    } finally {
      await i18n.changeLanguage("en");
    }
  });

  it("names the agent that did not start at Send", async () => {
    const spies = {
      ...handlers(),
      onConfirmDraft: vi.fn(async () => {
        throw new ApiError(400, "OpenCode did not start", {
          detail: {
            code: "engine_start_failed",
            params: { connection: "OpenCode" },
            message: "OpenCode did not start",
          },
        });
      }),
    };
    render(
      <ChannelCard
        item={DRAFT}
        docked
        currentSessionId="S-1"
        connections={CONNECTIONS}
        {...spies}
      />
    );
    fireEvent.click(screen.getByRole("button", { name: "Send" }));

    await waitFor(() =>
      expect(screen.getByRole("alert").textContent).toBe(
        "OpenCode did not start. Try again; details in the log."
      )
    );
  });

  it("shows the generic recap for an uncoded failure at Send", async () => {
    const spies = {
      ...handlers(),
      onConfirmDraft: vi.fn(async () => {
        throw new ApiError(400, "Boom", { detail: "Boom" });
      }),
    };
    render(
      <ChannelCard
        item={DRAFT}
        docked
        currentSessionId="S-1"
        connections={CONNECTIONS}
        {...spies}
      />
    );
    fireEvent.click(screen.getByRole("button", { name: "Send" }));

    await waitFor(() =>
      expect(screen.getByRole("alert").textContent).toBe(
        i18n.t("common:errors.unknown")
      )
    );
  });

  it("sends the effort the card shows when the draft names none", async () => {
    const spies = handlers();
    render(
      <ChannelCard
        item={{
          ...DRAFT,
          target: {
            new: { kind: "worker", connection: "effort-default", model: "m1" },
          },
        }}
        docked
        currentSessionId="S-1"
        connections={CONNECTIONS}
        {...spies}
      />
    );

    expect(selectText("Effort")).toBe("High");
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() =>
      expect(spies.onConfirmDraft).toHaveBeenCalledWith(
        "cd-1",
        {
          new: {
            kind: "worker",
            connection: "effort-default",
            model: "m1",
            effort: "high",
          },
        },
        "please review"
      )
    );
  });

  it("sends no effort when the model advertises none", async () => {
    const spies = handlers();
    render(
      <ChannelCard
        item={{
          ...DRAFT,
          target: {
            new: { kind: "worker", connection: "claude-pro", model: "sonnet" },
          },
        }}
        docked
        currentSessionId="S-1"
        connections={CONNECTIONS}
        {...spies}
      />
    );

    expect(screen.queryByLabelText("Effort")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() =>
      expect(spies.onConfirmDraft).toHaveBeenCalledWith(
        "cd-1",
        {
          new: {
            kind: "worker",
            connection: "claude-pro",
            model: "sonnet",
            effort: undefined,
          },
        },
        "please review"
      )
    );
  });

  it("cancels a draft with Cancel", async () => {
    const spies = handlers();
    render(
      <ChannelCard
        item={DRAFT}
        docked
        currentSessionId="S-1"
        connections={CONNECTIONS}
        {...spies}
      />
    );
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    await waitFor(() =>
      expect(spies.onCancelDraft).toHaveBeenCalledWith("cd-1")
    );
  });

  it("shows a waiting draft in the thread collapsed, with no Send", () => {
    render(
      <ChannelCard
        item={DRAFT}
        currentSessionId="S-1"
        connections={CONNECTIONS}
        {...handlers()}
      />
    );

    expect(
      screen.getByText("Waiting: it is above the message box")
    ).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Send" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Cancel" })).toBeNull();
    expect(screen.queryByLabelText("Target")).toBeNull();
  });

  it("shows the worker title of a draft in the dock and in the thread, else the lead's", () => {
    const withTitle: ChannelEvent = {
      ...DRAFT,
      from_title: "Lead",
      target: {
        new: {
          kind: "worker",
          title: "Item search and export",
          connection: "claude-pro",
          model: "sonnet",
        },
      },
    };
    const docked = render(
      <DraftDock
        draftsWaiting={[withTitle]}
        currentSessionId="S-1"
        connections={CONNECTIONS}
        {...handlers()}
      />
    );
    expect(docked.container.querySelector(".tcard__ref")?.textContent).toBe(
      "Item search and export"
    );
    cleanup();

    const inThread = render(
      <ChannelCard
        item={withTitle}
        currentSessionId="S-1"
        connections={CONNECTIONS}
        {...handlers()}
      />
    );
    expect(inThread.container.querySelector(".tcard__ref")?.textContent).toBe(
      "Item search and export"
    );
    cleanup();

    const withoutTitle = render(
      <DraftDock
        draftsWaiting={[{ ...DRAFT, from_title: "Lead" }]}
        currentSessionId="S-1"
        connections={CONNECTIONS}
        {...handlers()}
      />
    );
    expect(
      withoutTitle.container.querySelector(".tcard__ref")?.textContent
    ).toBe("Lead");
  });

  it("shows another project's draft without selectors and sends it with the scope", async () => {
    vi.mocked(listChannelTargets).mockClear();
    const spies = handlers();
    const item: ChannelEvent = {
      kind: "draft",
      draft_id: "cxd-1",
      message_id: 1,
      scope: "projects",
      from: "S-1",
      from_title: "Orchestrator",
      target: {
        project: "acme-api",
        project_name: "acme-api",
        session: "S-2",
        title: "Database choice",
      },
      text: "please review",
      status: "draft",
      created_at: "2026-10-27T10:00:00+00:00",
    };
    render(
      <DraftDock
        draftsWaiting={[item]}
        currentSessionId="S-1"
        connections={CONNECTIONS}
        {...spies}
      />
    );

    expect(screen.getByText("Message to another project")).toBeTruthy();
    expect(screen.getAllByText("acme-api · Database choice").length).toBe(2);
    expect(
      screen.getByText(
        "The two leads only exchange messages: neither can change the other's project."
      )
    ).toBeTruthy();
    expect(screen.queryByLabelText("Target")).toBeNull();
    expect(screen.queryByLabelText("Connection")).toBeNull();
    expect(screen.queryByLabelText("Model")).toBeNull();
    expect(screen.queryByLabelText("Effort")).toBeNull();
    expect(listChannelTargets).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() =>
      expect(spies.onConfirmDraft).toHaveBeenCalledWith(
        "cxd-1",
        item.target,
        "please review",
        "projects"
      )
    );
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    await waitFor(() =>
      expect(spies.onCancelDraft).toHaveBeenCalledWith("cxd-1", "projects")
    );
  });

  it("shows the project names of a message and makes the other project not a link", () => {
    const spies = handlers();
    const item: ChannelEvent = {
      kind: "message",
      message_id: 5,
      channel_id: "cx-1",
      scope: "projects",
      from: "S-2",
      from_title: "Lead B",
      from_kind: "reasoning",
      from_project: "petclinic",
      to: "S-1",
      to_title: "Lead A",
      to_kind: "reasoning",
      to_project: "acme",
      text: "hello",
      status: "delivered",
    };
    render(
      <ChannelCard
        item={item}
        currentSessionId="S-1"
        connections={CONNECTIONS}
        {...spies}
      />
    );

    expect(
      screen.getByText("Lead · petclinic → Lead · acme: Lead A")
    ).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Channel/ }));
    expect(screen.getByText("Lead · petclinic: Lead B")).toBeTruthy();
    expect(
      screen.queryByRole("button", { name: "Lead · petclinic: Lead B" })
    ).toBeNull();
    expect(
      screen.getByRole("button", { name: "Lead · acme: Lead A" })
    ).toBeTruthy();
  });

  it("shows Queued and the hint on a pending message, with no chat actions", () => {
    const spies = handlers();
    render(
      <ChannelCard
        item={{
          kind: "message",
          message_id: 7,
          channel_id: "ch-1",
          from: "S-1",
          from_title: "Plan and delegate",
          from_kind: "reasoning",
          to: "S-2",
          to_title: "S-00001 — Item search",
          to_kind: "worker",
          text: "queued text",
          status: "pending",
        }}
        currentSessionId="S-1"
        connections={CONNECTIONS}
        {...spies}
      />
    );

    fireEvent.click(screen.getByRole("button", { name: /Channel/ }));
    expect(screen.getByText("Queued")).toBeTruthy();
    expect(screen.getByText("Delivered when Worker is free")).toBeTruthy();
    expect(screen.getByText("queued text")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Send now" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Edit" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Drop" })).toBeNull();
  });

  it("shows a dropped draft as dropped, collapsed, with no buttons", () => {
    render(
      <ChannelCard
        item={{ ...DRAFT, status: "dropped" }}
        currentSessionId="S-1"
        connections={CONNECTIONS}
        {...handlers()}
      />
    );
    fireEvent.click(screen.getByRole("button", { name: /Channel/ }));
    expect(screen.getByText("Dropped")).toBeTruthy();
    expect(screen.getByText("please review")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Send" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Cancel" })).toBeNull();
  });

  it("opens only a pending message addressed to this session; delivered ones start collapsed", () => {
    const own = {
      kind: "message" as const,
      message_id: 8,
      channel_id: "ch-1",
      from: "S-1",
      from_title: "Orchestrator",
      from_kind: "reasoning" as const,
      to: "S-2",
      to_title: "Builder",
      to_kind: "worker" as const,
      text: "hello from me",
      status: "delivered",
    };
    const { unmount } = render(
      <ChannelCard
        item={own}
        currentSessionId="S-1"
        connections={CONNECTIONS}
        {...handlers()}
      />
    );
    expect(screen.queryByText("hello from me")).toBeNull();
    unmount();

    render(
      <ChannelCard
        item={{
          ...own,
          from: "S-2",
          from_title: "Builder",
          from_kind: "worker",
          to: "S-1",
          to_title: "Orchestrator",
          to_kind: "reasoning",
          text: "hello from them",
        }}
        currentSessionId="S-1"
        connections={CONNECTIONS}
        {...handlers()}
      />
    );
    expect(screen.queryByText("hello from them")).toBeNull();
    cleanup();

    render(
      <ChannelCard
        item={{
          ...own,
          from: "S-2",
          from_title: "Builder",
          from_kind: "worker",
          to: "S-1",
          to_title: "Orchestrator",
          to_kind: "reasoning",
          text: "queued for me",
          status: "pending",
        }}
        currentSessionId="S-1"
        connections={CONNECTIONS}
        {...handlers()}
      />
    );
    expect(screen.getByText("queued for me")).toBeTruthy();
    cleanup();

    render(
      <ChannelCard
        item={{ ...own, status: "pending", text: "queued for them" }}
        currentSessionId="S-1"
        connections={CONNECTIONS}
        {...handlers()}
      />
    );
    expect(screen.queryByText("queued for them")).toBeNull();
  });

  it("titles the message with channelTitle and puts the channel id in the body", () => {
    const spies = handlers();
    const run = {
      ...makeRun(),
      run_id: "S-2",
      kind: "session",
      task: "S-00001 — Item search",
      title: "S-00001 — Item search",
      model: "opencode-go/deepseek-v4.1-flash",
    };
    const { container } = render(
      <ChannelCard
        item={{
          kind: "message",
          message_id: 7,
          channel_id: "ch-1",
          from: "S-1",
          from_title: "Plan and delegate",
          from_kind: "reasoning",
          to: "S-2",
          to_title: "S-00001 — Item search",
          to_kind: "worker",
          text: "hello",
          status: "delivered",
        }}
        currentSessionId="S-1"
        connections={CONNECTIONS}
        runs={[run]}
        {...spies}
      />
    );
    expect(container.querySelector(".tcard__ref")?.textContent).toBe(
      "Lead → Worker: S-00001 — Item search"
    );
    expect(container.querySelector(".tcard__meta")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /Channel/ }));
    expect(screen.getByText("ch-1")).toBeTruthy();
    expect(screen.getByText("Lead: Plan and delegate")).toBeTruthy();
    expect(
      screen.getByText("Worker: S-00001 — Item search · deepseek-v4.1-flash")
    ).toBeTruthy();
  });

  it("opens the other session from the message header", () => {
    const spies = handlers();
    render(
      <ChannelCard
        item={{
          kind: "message",
          message_id: 8,
          channel_id: "ch-1",
          from: "S-1",
          from_title: "Orchestrator",
          from_kind: "reasoning",
          to: "S-2",
          to_title: "Builder",
          to_kind: "worker",
          text: "hello",
          status: "delivered",
        }}
        currentSessionId="S-1"
        connections={CONNECTIONS}
        {...spies}
      />
    );
    fireEvent.click(screen.getByRole("button", { name: /Channel/ }));
    fireEvent.click(screen.getByRole("button", { name: "Worker: Builder" }));
    expect(spies.onOpenRun).toHaveBeenCalledWith("S-2");
  });
});

const GATE: GateResult = {
  ok: true,
  number: 2,
  summary: "round 2",
  duration_ms: 1200,
  commands: [
    {
      repo: "demo-api",
      cmd: "uv run pytest -q",
      exit_code: 0,
      summary_line: "1013 passed",
      duration_ms: 1200,
      timed_out: false,
      skipped: false,
      output_url: "/api/gates/S-1/2/demo-api",
    },
  ],
};

describe("GateCard", () => {
  it("shows the commands and expands the stored output", async () => {
    render(<GateCard gate={GATE} />);
    // a passed checkpoint is one line until it is opened
    fireEvent.click(screen.getByRole("button", { name: /Checkpoint 2/ }));
    expect(screen.getByText("demo-api")).toBeTruthy();
    expect(screen.getByText("1013 passed")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Output" }));
    await waitFor(() =>
      expect(screen.getByText("the full output")).toBeTruthy()
    );
  });

  it("says skipped — no checks configured, never a green pass", () => {
    render(
      <GateCard
        gate={{
          ok: true,
          number: 3,
          summary: "nothing",
          commands: [],
          duration_ms: 0,
          skipped: "no checks configured for these repos",
        }}
      />
    );
    expect(screen.getByText("Skipped — no checks configured")).toBeTruthy();
    expect(
      screen.getByText(
        "No project checks are configured for this spec’s repos."
      )
    ).toBeTruthy();
    expect(screen.queryByText("passed")).toBeNull();
  });
});

describe("the draft of a worker with a spec", () => {
  it("shows the spec, the branch and the folder it starts in", () => {
    render(
      <ChannelCard
        item={{
          kind: "draft",
          draft_id: "cd-1",
          status: "draft",
          from: "S-1",
          text: "go",
          target: {
            new: {
              kind: "worker",
              title: "S-00001 — real title",
              connection: "claude-pro",
              model: "sonnet",
              start: {
                spec: "S-00001",
                repos: ["app"],
                branch: "feature/one",
                folder: "/w/one",
              },
            },
          },
        }}
        docked
        currentSessionId="S-1"
        connections={CONNECTIONS}
        onConfirmDraft={vi.fn()}
        onCancelDraft={vi.fn()}
        onOpenRun={vi.fn()}
      />
    );

    expect(screen.getByText("S-00001 — real title")).toBeTruthy();
    expect(screen.getByText("feature/one")).toBeTruthy();
    expect(screen.getByText("/w/one")).toBeTruthy();
  });
});
