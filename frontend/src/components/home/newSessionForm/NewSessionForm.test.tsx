// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { TodoItem } from "@/globals/ts/types/DataInterfaces";
import type {
  ConnectionInfo,
  RunSummary,
} from "@/globals/ts/types/ResInterfaces";
import { ApiError } from "@/api/config/apiClient";
import { createSession, sendMessage } from "@/api/SessionsApi";
import { addTodoSession } from "@/api/TodosApi";
import {
  deleteAttachment,
  fetchDraftAttachment,
  uploadAttachment,
} from "@/services/AttachmentsService";
import { pickOption, selectText, selectTrigger } from "@/testing/select";
import NewSessionForm from "./NewSessionForm";

vi.mock("@/api/SessionsApi", () => ({
  createSession: vi.fn(),
  sendMessage: vi.fn(),
}));

vi.mock("@/api/TodosApi", () => ({
  addTodoSession: vi.fn(),
  fetchTodos: vi.fn(),
}));

vi.mock("@/services/AttachmentsService", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/services/AttachmentsService")>()),
  uploadAttachment: vi.fn(),
  deleteAttachment: vi.fn(),
  fetchDraftAttachment: vi.fn(),
}));

const TODO: TodoItem = {
  id: "access-simplify",
  priority: 2,
  text: "raw",
  title: "Simpler access",
  see: "specs/S-00031.md",
  sessions: [],
};

const CONNECTIONS: ConnectionInfo[] = [
  {
    id: "claude-pro",
    label: "Claude Pro",
    harness: "claude-code",
    harness_label: "Claude Code",
    models: ["claude-opus-5-5", "claude-sonnet-5-5"],
    efforts: {
      "claude-opus-5-5": ["low", "medium", "high", "xhigh", "max", "default"],
      "claude-sonnet-5-5": ["low", "medium", "high", "xhigh", "max", "default"],
    },
    available: true,
    reason: null,
  },
  {
    id: "opencode",
    label: "OpenCode",
    harness: "opencode",
    harness_label: "OpenCode",
    models: ["opencode-go/deepseek-v4.1-flash", "opencode-go/kimi-k3"],
    model_sections: {
      "opencode-go/deepseek-v4.1-flash": "OpenCode Go",
      "opencode-go/kimi-k3": "OpenCode Go",
    },
    available: true,
    reason: null,
    efforts: {
      "opencode-go/deepseek-v4.1-flash": ["low", "high", "max", "default"],
    },
  },
  {
    id: "acp-agent",
    label: "ACP agent",
    harness: "opencode",
    harness_label: "OpenCode",
    models: [],
    available: true,
    reason: null,
  },
  {
    id: "off",
    label: "Off",
    harness: "claude-code",
    harness_label: "Claude Code",
    models: ["x"],
    available: false,
    reason: "no key",
  },
  {
    id: "default-only",
    label: "Default Only",
    harness: "claude-code",
    harness_label: "Claude Code",
    models: ["m"],
    available: true,
    reason: null,
    capabilities: {
      fork: true,
      resume: true,
      mcp_http: true,
      system_prompt: false,
      modes: ["default"],
      permission_modes: ["default"],
      write_guard: "policy",
      auto_review: false,
    },
  },
];

const REVIEWER_CONNECTION: ConnectionInfo = {
  id: "reviewer",
  label: "Reviewer",
  harness: "claude-code",
  harness_label: "Claude Code",
  models: ["opus"],
  available: true,
  reason: null,
  capabilities: {
    fork: true,
    resume: true,
    mcp_http: true,
    system_prompt: false,
    modes: ["default", "acceptEdits", "auto"],
    permission_modes: ["default", "acceptEdits", "auto"],
    write_guard: "hook",
    auto_review: true,
  },
};

const RUN = { run_id: "S-1", kind: "session" } as RunSummary;

function renderForm(onCreated = vi.fn()) {
  render(
    <NewSessionForm
      projectName="chassis"
      userName="ada"
      connections={CONNECTIONS}
      onCreated={onCreated}
    />
  );
  return onCreated;
}

beforeEach(() => {
  window.localStorage.clear();
  vi.mocked(uploadAttachment).mockReset();
  vi.mocked(fetchDraftAttachment).mockReset();
  vi.mocked(deleteAttachment).mockReset().mockResolvedValue(undefined);
  let count = 0;
  const url = URL as unknown as {
    createObjectURL: (blob: Blob) => string;
    revokeObjectURL: (value: string) => void;
  };
  url.createObjectURL = vi.fn(() => `blob:preview-${++count}`);
  url.revokeObjectURL = vi.fn();
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("NewSessionForm", () => {
  it("starts on Lead, with the kind tab above the box and only attach and send inside it", () => {
    renderForm();

    expect(screen.getByRole("heading", { name: /Hi ada/ })).toBeTruthy();
    expect(
      screen.getByRole("tab", { name: "Lead" }).getAttribute("aria-selected")
    ).toBe("true");
    expect(
      screen.getByRole("tab", { name: "Worker" }).getAttribute("aria-selected")
    ).toBe("false");
    // The new-session form asks for the permission mode too
    expect(selectText("Permission mode")).toBe("Ask");

    // the kind tab is its own row above the box
    const kindRow = document.querySelector(".home-kind") as HTMLElement;
    const box = document.querySelector(".comp-in") as HTMLElement;
    expect(kindRow.contains(screen.getByRole("tab", { name: "Worker" }))).toBe(
      true
    );
    expect(box.contains(kindRow)).toBe(false);

    // inside the box only the attach button and the send
    const bar = box.querySelector(".comp-bar") as HTMLElement;
    expect(
      within(bar)
        .getAllByRole("button")
        .map((item) => item.getAttribute("aria-label"))
    ).toEqual(["Attach files", "Start session"]);
    expect(
      (
        within(bar).getByRole("button", {
          name: "Attach files",
        }) as HTMLButtonElement
      ).disabled
    ).toBe(false);
    expect(
      (
        within(bar).getByRole("button", {
          name: "Start session",
        }) as HTMLButtonElement
      ).disabled
    ).toBe(true);

    // under the box: effort, connection, model — the first enabled model of the first connection
    expect(selectText("Effort")).toBe("Low");
    expect(selectText("Connection")).toBe("Claude Pro");
    expect(selectText("Model")).toBe("claude-opus-5-5");

    // no preset dropdown, no save-as-preset, no template chips
    expect(screen.queryByLabelText("Preset")).toBeNull();
    expect(screen.queryByRole("button", { name: "Save as preset" })).toBeNull();
    expect(document.querySelector(".home-tpl")).toBeNull();
  });

  it("starts on the first choice and keeps the model picked by hand when the kind changes", () => {
    renderForm();

    fireEvent.click(screen.getByRole("tab", { name: "Worker" }));
    expect(selectText("Model")).toBe("claude-opus-5-5");

    pickOption("Model", "claude-sonnet-5-5");
    expect(selectText("Model")).toBe("claude-sonnet-5-5");
    expect(selectText("Connection")).toBe("Claude Pro");
    // switching the kind keeps the current choice
    fireEvent.click(screen.getByRole("tab", { name: "Lead" }));
    expect(selectText("Model")).toBe("claude-sonnet-5-5");
  });

  it("shows a draft saved for the home (the onboarding's message) and creates the session only on Send", async () => {
    vi.mocked(createSession).mockResolvedValue(RUN);
    vi.mocked(sendMessage).mockResolvedValue({ status: "accepted" } as never);
    window.localStorage.setItem("chassis.draft.home", "Extract the context");
    renderForm();

    expect(
      (screen.getByLabelText("Message") as HTMLTextAreaElement).value
    ).toBe("Extract the context");
    expect(createSession).not.toHaveBeenCalled();
    fireEvent.keyDown(screen.getByLabelText("Message"), { key: "Enter" });
    await waitFor(() => expect(sendMessage).toHaveBeenCalled());
    expect(createSession).toHaveBeenCalledTimes(1);
    expect(sendMessage).toHaveBeenCalledWith("S-1", "Extract the context");
  });

  it("keeps the model and effort when the kind changes, and sends them", async () => {
    vi.mocked(createSession).mockResolvedValue(RUN);
    vi.mocked(sendMessage).mockResolvedValue({ status: "accepted" } as never);
    renderForm();

    pickOption("Model", "claude-sonnet-5-5");
    pickOption("Effort", "Low");
    fireEvent.click(screen.getByRole("tab", { name: "Worker" }));

    expect(selectText("Model")).toBe("claude-sonnet-5-5");
    expect(selectText("Effort")).toBe("Low");

    fireEvent.change(screen.getByLabelText("Message"), {
      target: { value: "go" },
    });
    fireEvent.keyDown(screen.getByLabelText("Message"), { key: "Enter" });
    await waitFor(() => expect(createSession).toHaveBeenCalled());
    expect(createSession).toHaveBeenCalledWith({
      kind: "worker",
      effort: "low",
      connection: "claude-pro",
      model: "claude-sonnet-5-5",
      permission_mode: "auto",
    });
  });

  it("starts a worker in auto and sends that mode", async () => {
    vi.mocked(createSession).mockResolvedValue(RUN);
    vi.mocked(sendMessage).mockResolvedValue({ status: "accepted" } as never);
    renderForm();

    fireEvent.click(screen.getByRole("tab", { name: "Worker" }));
    expect(selectText("Permission mode")).toBe("Auto");

    fireEvent.change(screen.getByLabelText("Message"), {
      target: { value: "go" },
    });
    fireEvent.keyDown(screen.getByLabelText("Message"), { key: "Enter" });
    await waitFor(() => expect(createSession).toHaveBeenCalled());
    expect(createSession).toHaveBeenCalledWith(
      expect.objectContaining({
        kind: "worker",
        permission_mode: "auto",
      })
    );
  });

  it("keeps asking for an orchestrator and sends the default mode", async () => {
    vi.mocked(createSession).mockResolvedValue(RUN);
    vi.mocked(sendMessage).mockResolvedValue({ status: "accepted" } as never);
    renderForm();

    expect(selectText("Permission mode")).toBe("Ask");

    fireEvent.change(screen.getByLabelText("Message"), {
      target: { value: "go" },
    });
    fireEvent.keyDown(screen.getByLabelText("Message"), { key: "Enter" });
    await waitFor(() => expect(createSession).toHaveBeenCalled());
    expect(createSession).toHaveBeenCalledWith(
      expect.objectContaining({ kind: "reasoning", permission_mode: "default" })
    );
  });

  it("sends the permission mode picked by hand", async () => {
    vi.mocked(createSession).mockResolvedValue(RUN);
    vi.mocked(sendMessage).mockResolvedValue({ status: "accepted" } as never);
    renderForm();

    fireEvent.click(screen.getByRole("tab", { name: "Worker" }));
    pickOption("Permission mode", "Accept edits");

    fireEvent.change(screen.getByLabelText("Message"), {
      target: { value: "go" },
    });
    fireEvent.keyDown(screen.getByLabelText("Message"), { key: "Enter" });
    await waitFor(() => expect(createSession).toHaveBeenCalled());
    expect(createSession).toHaveBeenCalledWith(
      expect.objectContaining({ permission_mode: "acceptEdits" })
    );
  });

  it("offers only the modes the agent has", () => {
    renderForm();

    pickOption("Connection", "Default Only");
    fireEvent.click(selectTrigger("Permission mode"));
    expect(
      within(screen.getByRole("listbox", { name: "Permission mode" }))
        .getAllByRole("option")
        .map((item) => item.textContent)
    ).toEqual(["Ask"]);
  });

  it("offers Auto for OpenCode and hides it in a Restricted project", () => {
    const { unmount } = render(
      <NewSessionForm
        projectName="chassis"
        connections={CONNECTIONS}
        onCreated={vi.fn()}
      />
    );
    pickOption("Connection", "OpenCode");
    fireEvent.click(screen.getByRole("tab", { name: "Worker" }));
    expect(selectText("Permission mode")).toBe("Auto");
    fireEvent.click(selectTrigger("Permission mode"));
    expect(
      within(screen.getByRole("listbox", { name: "Permission mode" }))
        .getByRole("option", { name: "Auto" })
        .getAttribute("title")
    ).toBe(
      "Never asks: every action runs with your own permissions, even outside the project."
    );
    unmount();

    render(
      <NewSessionForm
        projectName="chassis"
        connections={CONNECTIONS}
        onCreated={vi.fn()}
        trusted={false}
      />
    );
    pickOption("Connection", "OpenCode");
    fireEvent.click(screen.getByRole("tab", { name: "Worker" }));
    expect(selectText("Permission mode")).toBe("Ask");
    fireEvent.click(selectTrigger("Permission mode"));
    expect(
      within(
        screen.getByRole("listbox", { name: "Permission mode" })
      ).queryByRole("option", { name: "Auto" })
    ).toBeNull();
  });

  it("uses the connection's reviewed hint for Auto", () => {
    render(
      <NewSessionForm
        projectName="chassis"
        connections={[...CONNECTIONS, REVIEWER_CONNECTION]}
        onCreated={vi.fn()}
      />
    );
    pickOption("Connection", "Reviewer");
    fireEvent.click(screen.getByRole("tab", { name: "Worker" }));
    fireEvent.click(selectTrigger("Permission mode"));
    expect(
      within(screen.getByRole("listbox", { name: "Permission mode" }))
        .getByRole("option", { name: "Auto" })
        .getAttribute("title")
    ).toBe(
      "The agent reviews risky actions by itself and asks you only when it is stopped. Reviews may use some of your plan."
    );
  });

  it("offers only the models of the chosen provider and resets the effort", () => {
    renderForm();

    pickOption("Connection", "OpenCode");
    // another connection: its first model, its name without the provider prefix
    expect(selectText("Model")).toBe("deepseek-v4.1-flash");
    // medium is not offered by this model: the effort goes back to its default
    expect(selectText("Effort")).toBe("Low");

    fireEvent.click(selectTrigger("Model"));
    expect(
      within(screen.getByRole("listbox", { name: "Model" }))
        .getAllByRole("option")
        .map((item) => item.textContent)
    ).toEqual(["deepseek-v4.1-flash", "kimi-k3"]);
    // its models under the section OpenCode writes
    const groups = within(
      screen.getByRole("listbox", { name: "Model" })
    ).getAllByRole("group");
    expect(groups.map((group) => group.getAttribute("aria-label"))).toEqual([
      "OpenCode Go",
    ]);
    fireEvent.keyDown(selectTrigger("Model"), { key: "Escape" });

    // back to Claude Pro: the remembered model belongs to OpenCode, so this one takes its first
    pickOption("Connection", "Claude Pro");
    expect(selectText("Model")).toBe("claude-opus-5-5");
  });

  it("hides the effort when the model offers no levels, and names the ACP default model", () => {
    renderForm();

    pickOption("Connection", "ACP agent");
    expect(selectText("Model")).toBe("The agent's default model");
    expect(screen.queryByRole("button", { name: "Effort" })).toBeNull();
  });

  it("offers the effort the ACP model advertises, and remembers the choice per kind", () => {
    renderForm();

    pickOption("Connection", "OpenCode");
    fireEvent.click(selectTrigger("Effort"));
    const options = within(screen.getByRole("listbox", { name: "Effort" }))
      .getAllByRole("option")
      .map((item) => item.textContent);
    expect(options).toEqual(["Low", "High", "Max", "Default"]);
    fireEvent.keyDown(selectTrigger("Effort"), { key: "Escape" });

    pickOption("Effort", "High");
    const stored = JSON.parse(
      window.localStorage.getItem("chassis.start.chassis.reasoning") ?? "{}"
    ) as { model?: string; effort?: string };
    expect(stored).toEqual({
      model: "opencode|opencode-go/deepseek-v4.1-flash",
      effort: "high",
    });
  });

  it("names the Claude models as Claude Code's /model does", () => {
    const named = CONNECTIONS.map((item) =>
      item.id === "claude-pro"
        ? { ...item, model_labels: { "claude-opus-5-5": "Opus 5.5" } }
        : item
    );
    render(
      <NewSessionForm
        projectName="chassis"
        connections={named}
        onCreated={vi.fn()}
      />
    );

    expect(selectText("Model")).toBe("Opus 5.5");
  });

  it("says when the model list is the saved one", () => {
    const stale = CONNECTIONS.map((item) =>
      item.id === "claude-pro" ? { ...item, models_stale: true } : item
    );
    render(
      <NewSessionForm
        projectName="chassis"
        connections={stale}
        onCreated={vi.fn()}
      />
    );

    expect(screen.getByText("The model list was not refreshed.")).toBeTruthy();
    pickOption("Connection", "OpenCode");
    expect(screen.queryByText("The model list was not refreshed.")).toBeNull();
  });

  it("starts from the default model and effort the user set for the provider", () => {
    const withDefaults = CONNECTIONS.map((item) =>
      item.id === "claude-pro"
        ? {
            ...item,
            default_model: "claude-sonnet-5-5",
            default_effort: "high",
          }
        : item
    );
    render(
      <NewSessionForm
        projectName="chassis"
        connections={withDefaults}
        onCreated={vi.fn()}
      />
    );

    expect(selectText("Model")).toBe("claude-sonnet-5-5");
    expect(selectText("Effort")).toBe("High");
  });

  it("lets the provider default win over the remembered model and effort", () => {
    window.localStorage.setItem(
      "chassis.start.chassis.reasoning",
      JSON.stringify({ model: "claude-pro|claude-opus-5-5", effort: "low" })
    );
    const withDefaults = CONNECTIONS.map((item) =>
      item.id === "claude-pro"
        ? {
            ...item,
            default_model: "claude-sonnet-5-5",
            default_effort: "medium",
          }
        : item
    );
    render(
      <NewSessionForm
        projectName="chassis"
        connections={withDefaults}
        onCreated={vi.fn()}
      />
    );

    expect(selectText("Connection")).toBe("Claude Pro");
    expect(selectText("Model")).toBe("claude-sonnet-5-5");
    expect(selectText("Effort")).toBe("Medium");

    // a manual choice wins, and stays when the kind changes
    pickOption("Effort", "High");
    fireEvent.click(screen.getByRole("tab", { name: "Worker" }));
    expect(selectText("Model")).toBe("claude-sonnet-5-5");
    expect(selectText("Effort")).toBe("High");
  });

  it("says Loading while the catalog is read, and No model available only once it is empty", () => {
    const view = render(
      <NewSessionForm
        projectName="chassis"
        connections={[]}
        connectionsLoading
        onCreated={vi.fn()}
      />
    );
    expect(selectText("Model")).toBe("Loading…");

    view.rerender(
      <NewSessionForm
        projectName="chassis"
        connections={[]}
        connectionsLoading={false}
        onCreated={vi.fn()}
      />
    );
    expect(selectText("Model")).toBe("No model available");
  });

  it("shows no model-gone error while the catalog is still loading", () => {
    window.localStorage.setItem(
      "chassis.start.chassis.reasoning",
      JSON.stringify({ model: "claude-pro|claude-opus-5-5", effort: "medium" })
    );
    const view = render(
      <NewSessionForm
        projectName="chassis"
        connections={[]}
        connectionsLoading
        onCreated={vi.fn()}
      />
    );
    // The list has not arrived yet: an empty one is "not yet", not "the model is gone".
    expect(
      screen.queryByText(
        "This model is no longer available: pick an existing one."
      )
    ).toBeNull();

    view.rerender(
      <NewSessionForm
        projectName="chassis"
        connections={[]}
        connectionsLoading={false}
        onCreated={vi.fn()}
      />
    );
    expect(
      screen.getByText(
        "This model is no longer available: pick an existing one."
      )
    ).toBeTruthy();
  });

  it("restores the choice remembered for this project and kind", () => {
    window.localStorage.setItem(
      "chassis.start.chassis.reasoning",
      JSON.stringify({ model: "claude-pro|claude-opus-5-5", effort: "high" })
    );
    renderForm();

    expect(selectText("Model")).toBe("claude-opus-5-5");
    expect(selectText("Effort")).toBe("High");
  });

  it("opens the session at once, before the answer, with the start stages", async () => {
    vi.mocked(createSession).mockResolvedValue(RUN);
    vi.mocked(sendMessage).mockResolvedValue({ status: "accepted" } as never);
    const onStarting = vi.fn();
    const onCreated = vi.fn();
    const onStarted = vi.fn();
    render(
      <NewSessionForm
        projectName="chassis"
        connections={CONNECTIONS}
        onStarting={onStarting}
        onCreated={onCreated}
        onStarted={onStarted}
      />
    );
    fireEvent.change(screen.getByLabelText("Message"), {
      target: { value: "go" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Start session" }));

    await waitFor(() => expect(onStarted).toHaveBeenCalled());
    expect(onStarting).toHaveBeenCalledWith({
      text: "go",
      agent: "Claude Pro",
      connection: "claude-pro",
    });
    expect(onCreated).toHaveBeenCalledWith(RUN);
    expect(onStarting.mock.invocationCallOrder[0]).toBeLessThan(
      onCreated.mock.invocationCallOrder[0]
    );
    expect(sendMessage).toHaveBeenCalledWith("S-1", "go");
  });

  it("creates a reasoning session and sends the first message on Enter", async () => {
    vi.mocked(createSession).mockResolvedValue(RUN);
    vi.mocked(sendMessage).mockResolvedValue({ status: "accepted" } as never);
    const onCreated = renderForm();

    fireEvent.change(screen.getByLabelText("Message"), {
      target: { value: "where are we" },
    });
    fireEvent.keyDown(screen.getByLabelText("Message"), {
      key: "Enter",
      shiftKey: true,
    });
    expect(createSession).not.toHaveBeenCalled();

    fireEvent.keyDown(screen.getByLabelText("Message"), { key: "Enter" });

    await waitFor(() => expect(onCreated).toHaveBeenCalledWith(RUN));
    expect(createSession).toHaveBeenCalledWith({
      kind: "reasoning",
      effort: "low",
      connection: "claude-pro",
      model: "claude-opus-5-5",
      permission_mode: "default",
    });
    expect(sendMessage).toHaveBeenCalledWith("S-1", "where are we");
  });

  it("empties the model a new list no longer offers and blocks sending until one is picked", () => {
    const { rerender } = render(
      <NewSessionForm
        projectName="chassis"
        connections={CONNECTIONS}
        onCreated={vi.fn()}
      />
    );
    pickOption("Model", "claude-sonnet-5-5");
    fireEvent.change(screen.getByLabelText("Message"), {
      target: { value: "go" },
    });
    const shrunk = CONNECTIONS.map((item) =>
      item.id === "claude-pro" ? { ...item, models: ["claude-opus-5-5"] } : item
    );

    rerender(
      <NewSessionForm
        projectName="chassis"
        connections={shrunk}
        onCreated={vi.fn()}
      />
    );

    expect(
      screen.getByText(
        "This model is no longer available: pick an existing one."
      )
    ).toBeTruthy();
    fireEvent.keyDown(screen.getByLabelText("Message"), { key: "Enter" });
    expect(createSession).not.toHaveBeenCalled();

    pickOption("Model", "claude-opus-5-5");
    expect(
      screen.queryByText(
        "This model is no longer available: pick an existing one."
      )
    ).toBeNull();
  });

  it("asks for another model when the remembered one is no longer offered", () => {
    window.localStorage.clear();
    const first = render(
      <NewSessionForm
        projectName="chassis"
        connections={CONNECTIONS}
        onCreated={vi.fn()}
      />
    );
    pickOption("Model", "claude-sonnet-5-5");
    first.unmount();

    // The agent now lists only one of the two: the remembered model is gone.
    const shrunk = CONNECTIONS.map((item) =>
      item.id === "claude-pro"
        ? { ...item, offered_models: ["claude-opus-5-5"] }
        : item
    );
    render(
      <NewSessionForm
        projectName="chassis"
        connections={shrunk}
        onCreated={vi.fn()}
      />
    );

    expect(
      screen.getByText(
        "This model is no longer available: pick an existing one."
      )
    ).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Message"), {
      target: { value: "go" },
    });
    fireEvent.keyDown(screen.getByLabelText("Message"), { key: "Enter" });
    expect(createSession).not.toHaveBeenCalled();

    pickOption("Model", "claude-opus-5-5");
    expect(
      screen.queryByText(
        "This model is no longer available: pick an existing one."
      )
    ).toBeNull();
  });

  it("opens a worker by hand as a normal session with the worker tag, no spec draft", async () => {
    vi.mocked(createSession).mockResolvedValue(RUN);
    vi.mocked(sendMessage).mockResolvedValue({ status: "accepted" } as never);
    const onCreated = renderForm();

    fireEvent.click(screen.getByRole("tab", { name: "Worker" }));
    fireEvent.change(screen.getByLabelText("Message"), {
      target: { value: "ping" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Start session" }));

    await waitFor(() => expect(onCreated).toHaveBeenCalledWith(RUN));
    expect(createSession).toHaveBeenCalledWith({
      kind: "worker",
      connection: "claude-pro",
      model: "claude-opus-5-5",
      effort: "low",
      permission_mode: "auto",
    });
    expect(sendMessage).toHaveBeenCalledWith("S-1", "ping");
  });

  it("sends a spec named in a worker text as a normal message: no worktree, no kickoff", async () => {
    vi.mocked(createSession).mockResolvedValue(RUN);
    vi.mocked(sendMessage).mockResolvedValue({ status: "accepted" } as never);
    const onCreated = renderForm();

    fireEvent.click(screen.getByRole("tab", { name: "Worker" }));
    fireEvent.change(screen.getByLabelText("Message"), {
      target: { value: "S-00040\nkeep the old route name" },
    });
    fireEvent.keyDown(screen.getByLabelText("Message"), { key: "Enter" });

    await waitFor(() => expect(onCreated).toHaveBeenCalledWith(RUN));
    expect(createSession).toHaveBeenCalledWith({
      kind: "worker",
      connection: "claude-pro",
      model: "claude-opus-5-5",
      effort: "low",
      permission_mode: "auto",
    });
    expect(sendMessage).toHaveBeenCalledWith(
      "S-1",
      "S-00040\nkeep the old route name"
    );
  });

  it("keeps the form and its message when the agent refuses the first turn", async () => {
    vi.mocked(createSession).mockResolvedValue(RUN);
    vi.mocked(sendMessage).mockRejectedValue(
      new ApiError(502, "Insufficient balance", {
        detail: {
          code: "first_turn_failed",
          params: { connection: "Claude Pro", model: "Opus 5.5" },
          message: "Insufficient balance",
        },
      })
    );
    const onCreated = vi.fn();
    const onStartFailed = vi.fn();
    render(
      <NewSessionForm
        projectName="chassis"
        connections={CONNECTIONS}
        onCreated={onCreated}
        onStartFailed={onStartFailed}
      />
    );

    fireEvent.change(screen.getByLabelText("Message"), {
      target: { value: "go" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Start session" }));

    // The short recap with the names from the data, never the backend's text.
    expect(await screen.findByText(/Claude Pro.*Opus 5\.5/)).toBeTruthy();
    expect(screen.queryByText("Insufficient balance")).toBeNull();
    // The page goes back to the form, which keeps its message.
    await waitFor(() => expect(onStartFailed).toHaveBeenCalled());
    expect(
      (screen.getByLabelText("Message") as HTMLTextAreaElement).value
    ).toBe("go");
  });

  it("opens the session when the first message fails for another reason", async () => {
    vi.mocked(createSession).mockResolvedValue(RUN);
    // Only a 502 means the server threw the session away: a network error leaves it there,
    // so the form empties and opens it, as before.
    vi.mocked(sendMessage).mockRejectedValue(new Error("network down"));
    const onCreated = renderForm();

    fireEvent.change(screen.getByLabelText("Message"), {
      target: { value: "go" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Start session" }));

    await waitFor(() => expect(onCreated).toHaveBeenCalledWith(RUN));
    expect(
      (screen.getByLabelText("Message") as HTMLTextAreaElement).value
    ).toBe("");
  });

  it("shows the error when the session cannot be created", async () => {
    vi.mocked(createSession).mockRejectedValue(
      new Error("provider unavailable")
    );
    const onCreated = renderForm();

    fireEvent.change(screen.getByLabelText("Message"), {
      target: { value: "hi" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Start session" }));

    expect(await screen.findByText("provider unavailable")).toBeTruthy();
    expect(onCreated).not.toHaveBeenCalled();
    expect(sendMessage).not.toHaveBeenCalled();
  });

  it("pins the todo, prefills the first message and links the session after the first send", async () => {
    vi.mocked(createSession).mockResolvedValue(RUN);
    vi.mocked(sendMessage).mockResolvedValue({ status: "accepted" } as never);
    vi.mocked(addTodoSession).mockResolvedValue({ ...TODO, sessions: ["S-1"] });
    const onCreated = vi.fn();
    render(
      <NewSessionForm
        projectName="chassis"
        connections={CONNECTIONS}
        onCreated={onCreated}
        todo={TODO}
        start={{
          kind: "reasoning",
          model: "claude-pro|claude-opus-5-5",
          effort: "high",
        }}
      />
    );

    expect(screen.getByText("Simpler access")).toBeTruthy();
    expect(screen.queryByText(/che facciamo oggi/)).toBeNull();
    const message = screen.getByLabelText("Message") as HTMLTextAreaElement;
    expect(message.value).toBe(
      "Work on todo `access-simplify`: Simpler access\nContext: @.chassis/specs/S-00031.md\n\n"
    );
    expect(createSession).not.toHaveBeenCalled();

    fireEvent.change(message, {
      target: { value: `${message.value}Keep the cookie lifetime in mind.` },
    });
    fireEvent.keyDown(message, { key: "Enter" });

    await waitFor(() => expect(onCreated).toHaveBeenCalledWith(RUN));
    expect(createSession).toHaveBeenCalledWith(
      expect.objectContaining({
        kind: "reasoning",
        connection: "claude-pro",
        model: "claude-opus-5-5",
        effort: "high",
      })
    );
    expect(addTodoSession).toHaveBeenCalledWith("access-simplify", "S-1");
  });

  it("opens a worker todo whose see: names a spec as a normal worker session", async () => {
    vi.mocked(createSession).mockResolvedValue(RUN);
    vi.mocked(sendMessage).mockResolvedValue({ status: "accepted" } as never);
    render(
      <NewSessionForm
        projectName="chassis"
        connections={CONNECTIONS}
        onCreated={vi.fn()}
        todo={TODO}
        start={{
          kind: "worker",
          model: "claude-pro|claude-opus-5-5",
          effort: "low",
        }}
      />
    );

    fireEvent.keyDown(screen.getByLabelText("Message"), { key: "Enter" });

    await waitFor(() => expect(createSession).toHaveBeenCalled());
    expect(createSession).toHaveBeenCalledWith(
      expect.objectContaining({ kind: "worker" })
    );
    expect(vi.mocked(createSession).mock.calls[0][0]).not.toHaveProperty(
      "spec"
    );
    // the todo context (with the spec path) is the first message
    await waitFor(() =>
      expect(sendMessage).toHaveBeenCalledWith(
        "S-1",
        expect.stringContaining("specs/S-00031.md")
      )
    );
  });

  it("opens a worker todo whose see: is not a spec file as a normal worker session", async () => {
    vi.mocked(createSession).mockResolvedValue(RUN);
    vi.mocked(sendMessage).mockResolvedValue({ status: "accepted" } as never);
    render(
      <NewSessionForm
        projectName="chassis"
        connections={CONNECTIONS}
        onCreated={vi.fn()}
        todo={{ ...TODO, see: "memory/topics/access.md" }}
        start={{
          kind: "worker",
          model: "claude-pro|claude-opus-5-5",
          effort: "low",
        }}
      />
    );

    fireEvent.keyDown(screen.getByLabelText("Message"), { key: "Enter" });

    await waitFor(() =>
      expect(createSession).toHaveBeenCalledWith(
        expect.objectContaining({ kind: "worker" })
      )
    );
    expect(vi.mocked(createSession).mock.calls[0][0]).not.toHaveProperty(
      "spec"
    );
  });

  it("creates nothing when the todo init screen is cancelled", () => {
    const onCancelTodo = vi.fn();
    render(
      <NewSessionForm
        projectName="chassis"
        connections={CONNECTIONS}
        onCreated={vi.fn()}
        todo={TODO}
        onCancelTodo={onCancelTodo}
      />
    );
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onCancelTodo).toHaveBeenCalled();
    expect(createSession).not.toHaveBeenCalled();
    expect(addTodoSession).not.toHaveBeenCalled();
  });

  it("attaches a file and starts the session with its id, even with no text", async () => {
    const info = {
      id: "att-0123456789abcdef",
      name: "brief.pdf",
      size: 10,
      mime: "application/pdf",
    };
    vi.mocked(uploadAttachment).mockResolvedValue(info);
    vi.mocked(createSession).mockResolvedValue(RUN);
    vi.mocked(sendMessage).mockResolvedValue({ status: "accepted" } as never);
    const onStarting = vi.fn();
    const onCreated = vi.fn();
    render(
      <NewSessionForm
        projectName="chassis"
        userName="ada"
        connections={CONNECTIONS}
        onStarting={onStarting}
        onCreated={onCreated}
      />
    );
    const file = new File(["%PDF"], "brief.pdf", { type: "application/pdf" });

    fireEvent.change(
      document.querySelector('input[type="file"]') as HTMLInputElement,
      {
        target: { files: [file] },
      }
    );
    await waitFor(() => expect(screen.getByText("brief.pdf")).toBeTruthy());

    const start = screen.getByRole("button", {
      name: "Start session",
    }) as HTMLButtonElement;
    expect(start.disabled).toBe(false);
    fireEvent.click(start);

    await waitFor(() => expect(onCreated).toHaveBeenCalledWith(RUN));
    expect(onStarting).toHaveBeenCalledWith({
      text: "",
      agent: "Claude Pro",
      connection: "claude-pro",
      attachments: [info],
    });
    expect(sendMessage).toHaveBeenCalledWith("S-1", "", [info.id]);
    await waitFor(() => expect(screen.queryByText("brief.pdf")).toBeNull());
  });

  it("keeps the attached files when the first turn is refused", async () => {
    const info = {
      id: "att-0123456789abcdef",
      name: "brief.pdf",
      size: 10,
      mime: "application/pdf",
    };
    vi.mocked(uploadAttachment).mockResolvedValue(info);
    vi.mocked(createSession).mockResolvedValue(RUN);
    vi.mocked(sendMessage).mockRejectedValueOnce(
      new ApiError(502, "the agent refused")
    );
    const onStartFailed = vi.fn();
    render(
      <NewSessionForm
        projectName="chassis"
        userName="ada"
        connections={CONNECTIONS}
        onCreated={vi.fn()}
        onStartFailed={onStartFailed}
      />
    );
    const file = new File(["%PDF"], "brief.pdf", { type: "application/pdf" });

    fireEvent.change(
      document.querySelector('input[type="file"]') as HTMLInputElement,
      {
        target: { files: [file] },
      }
    );
    await waitFor(() => expect(screen.getByText("brief.pdf")).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: "Start session" }));

    await waitFor(() => expect(onStartFailed).toHaveBeenCalled());
    expect(screen.getByText("brief.pdf")).toBeTruthy();
    const keys = Object.keys(window.localStorage).filter((key) =>
      key.startsWith("chassis.attachments.")
    );
    expect(keys).toHaveLength(1);
  });
});
