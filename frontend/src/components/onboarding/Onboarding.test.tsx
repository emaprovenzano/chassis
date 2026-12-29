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
import type { ConnectionInfo } from "@/globals/ts/types/ResInterfaces";
import { putAppSettings } from "@/api/ProjectsApi";
import {
  checkBackup,
  fetchBackup,
  listBackup,
  restoreBackup,
} from "@/api/MemoryApi";
import {
  createSession,
  checkConnection,
  listHarnesses,
  removeConnection,
  saveConnection,
} from "@/api/SessionsApi";
import {
  addProject,
  fetchAppSettings,
  fetchProjects,
  planInit,
} from "@/api/ProjectsApi";
import { setLanguage } from "@/libs/lang/i18n";
import { openProject } from "@/services/RouteService";
import Onboarding from "./Onboarding";

vi.mock("@/api/ProjectsApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/api/ProjectsApi")>()),
  putAppSettings: vi.fn(),
  planInit: vi.fn(),
  addProject: vi.fn(),
  fetchProjects: vi.fn(),
  fetchAppSettings: vi.fn(),
  fetchSuggestions: vi.fn().mockResolvedValue([]),
  folderDialogAvailable: vi.fn().mockResolvedValue({ available: false }),
}));
vi.mock("@/api/MemoryApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/api/MemoryApi")>()),
  checkBackup: vi.fn(),
  fetchBackup: vi.fn(),
  listBackup: vi.fn(),
  restoreBackup: vi.fn(),
}));
vi.mock("@/api/SessionsApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/api/SessionsApi")>()),
  checkConnection: vi.fn(),
  createSession: vi.fn(),
  listHarnesses: vi.fn(),
  removeConnection: vi.fn(),
  saveConnection: vi.fn(),
}));
vi.mock("@/services/RouteService", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/services/RouteService")>()),
  openProject: vi.fn(),
}));
vi.mock("@/services/SettingsService", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/services/SettingsService")>()),
  getEditors: vi.fn(),
}));

import { getEditors } from "@/services/SettingsService";

const CLAUDE: ConnectionInfo = {
  id: "claude-pro",
  label: "Claude Pro",
  harness: "claude-code",
  harness_label: "Claude Code",
  models: ["opus", "sonnet"],
  available: true,
  reason: null,
};

const HARNESSES = [
  {
    id: "claude-code",
    label: "Claude Code",
    installed: true,
    missing: [],
    verified: true,
    supports_endpoint: true,
    login_hint: "claude login",
    configured: ["claude-pro"],
  },
  {
    id: "codex",
    label: "Codex",
    installed: true,
    missing: [],
    verified: true,
    supports_endpoint: false,
    login_hint: "codex login",
    configured: [],
  },
  {
    id: "opencode",
    label: "OpenCode",
    installed: false,
    missing: ["opencode"],
    verified: true,
    docs: "https://opencode.ai/docs",
    supports_endpoint: false,
    login_hint: "",
    configured: [],
  },
];

beforeEach(async () => {
  vi.mocked(putAppSettings)
    .mockReset()
    .mockResolvedValue({} as never);
  vi.mocked(fetchAppSettings)
    .mockReset()
    .mockResolvedValue({
      editor: { command: "", resolved: null },
      editors: [],
    } as never);
  vi.mocked(checkBackup).mockReset().mockResolvedValue({ ok: true });
  vi.mocked(fetchBackup)
    .mockReset()
    .mockResolvedValue({ backup: "", restorable: [] } as never);
  vi.mocked(listBackup).mockReset().mockResolvedValue([]);
  vi.mocked(fetchProjects).mockReset().mockResolvedValue([]);
  vi.mocked(listHarnesses).mockReset().mockResolvedValue(HARNESSES);
  vi.mocked(saveConnection).mockReset().mockResolvedValue(CLAUDE);
  vi.mocked(removeConnection)
    .mockReset()
    .mockResolvedValue({ id: "x", enabled: false });
  vi.mocked(getEditors).mockReset().mockResolvedValue([]);
  await setLanguage("en");
});
afterEach(cleanup);

function renderOnboarding(
  extra: Partial<Parameters<typeof Onboarding>[0]> = {}
) {
  const onFinished = vi.fn();
  render(
    <Onboarding
      connections={[CLAUDE]}
      onRefreshConnections={vi.fn()}
      onFinished={onFinished}
      onProjectAdded={vi.fn()}
      {...extra}
    />
  );
  return { onFinished };
}

/** Open a select of step 2 by its name and pick an option: nothing is preselected. */
async function pick(name: string, option: string) {
  fireEvent.click(screen.getByRole("button", { name }));
  fireEvent.click(await screen.findByRole("option", { name: option }));
}

/** Step 3: check Claude Code and press Next; the step moves on by itself once it is linked. */
async function leaveAgents() {
  fireEvent.click(await screen.findByRole("checkbox", { name: "Claude Code" }));
  fireEvent.click(screen.getByRole("button", { name: "Next" }));
  await screen.findByText("Models", {}, { timeout: 4000 });
}

/** Step 4: both choices, then Next. */
async function chooseModels() {
  await pick("Conversations: Agent", "Claude Pro");
  await pick("Conversations: Model", "opus");
  await pick("Automatic memory notes: Agent", "Claude Pro");
  await pick("Automatic memory notes: Model", "sonnet");
  fireEvent.click(screen.getByRole("button", { name: "Next" }));
}

/** Step 1: Next starts creating the memory; the progress view's own Next then moves on. */
async function leaveMemory() {
  fireEvent.click(screen.getByRole("button", { name: "Next" }));
  fireEvent.click(await screen.findByRole("button", { name: "Next" }));
}

/** Go to step n (1 to 5) by the shortest way: memory from scratch, a name, Claude Code, models. */
async function toStep(n: number) {
  if (n === 1) {
    return;
  }
  await leaveMemory();
  await screen.findByPlaceholderText("Your name");
  if (n === 2) {
    return;
  }
  fireEvent.change(screen.getByPlaceholderText("Your name"), {
    target: { value: "Ada" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Next" }));
  await screen.findByText("Agents");
  if (n === 3) {
    return;
  }
  await leaveAgents();
  if (n === 4) {
    return;
  }
  await chooseModels();
  await screen.findByText("First project");
}

describe("Onboarding", () => {
  it("step 1 is the memory: from scratch it saves through the settings, which create the user memory", async () => {
    renderOnboarding();
    expect(screen.getByText("Step 1 of 6")).toBeTruthy();
    expect(screen.getByText("Memory")).toBeTruthy();
    expect(putAppSettings).not.toHaveBeenCalled(); // nothing is created before Next
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    await waitFor(() =>
      expect(putAppSettings).toHaveBeenCalledWith({ memory: { backup: "" } })
    );
    // Only the progress view is left: the check, the message and Next; the rest of the step is gone.
    expect(await screen.findByText("Memory created")).toBeTruthy();
    expect(
      screen.queryByRole("tab", { name: "No, I start from scratch" })
    ).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(await screen.findByText("Step 2 of 6")).toBeTruthy();
  });

  it("step 2 writes the language, the theme and the name through the settings", async () => {
    renderOnboarding();
    await toStep(2);
    expect(screen.getByText("Step 2 of 6")).toBeTruthy();
    fireEvent.change(screen.getByPlaceholderText("Your name"), {
      target: { value: "Ada" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    await waitFor(() =>
      expect(putAppSettings).toHaveBeenCalledWith({
        language: "en",
        theme: expect.stringMatching(/^(light|dark)$/),
        onboarded: false,
        user_name: "Ada",
      })
    );
    expect(await screen.findByText("Step 3 of 6")).toBeTruthy();
  });

  it("step 2 proposes a detected editor and saves it with the rest", async () => {
    vi.mocked(fetchAppSettings).mockResolvedValue({
      editor: { command: "", resolved: "/usr/bin/code" },
      editors: [{ command: "/usr/bin/code", label: "VS Code", icon: "" }],
    } as never);
    vi.mocked(getEditors).mockResolvedValue([
      { command: "/usr/bin/code", label: "VS Code", icon: "" },
    ]);
    renderOnboarding();
    await toStep(2);
    expect((await screen.findAllByText("VS Code")).length).toBeGreaterThan(0);
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    await waitFor(() =>
      expect(putAppSettings).toHaveBeenCalledWith(
        expect.objectContaining({ editor: "/usr/bin/code" })
      )
    );
  });

  it("step 2 picks the language from a dropdown and the theme from cards, both at once", async () => {
    renderOnboarding();
    await toStep(2);
    expect(screen.queryByRole("tab", { name: "Italiano" })).toBeNull();
    await pick("Language", "Italiano");
    await waitFor(() => expect(screen.getByText("Passo 2 di 6")).toBeTruthy());
    fireEvent.click(screen.getByRole("radio", { name: "Scuro" }));
    expect(window.localStorage.getItem("chassis.theme")).toBe("dark");
    expect(
      (screen.getByRole("radio", { name: "Scuro" }) as HTMLInputElement).checked
    ).toBe(true);
  });

  it("Skip for now keeps the defaults: the language and the theme shown are written, no name", async () => {
    renderOnboarding();
    await toStep(2);
    fireEvent.click(screen.getByRole("button", { name: "Skip for now" }));
    await waitFor(() =>
      expect(putAppSettings).toHaveBeenCalledWith({
        language: "en",
        theme: expect.stringMatching(/^(light|dark)$/),
        onboarded: false,
      })
    );
    expect(await screen.findByText("Step 3 of 6")).toBeTruthy();
  });

  it("a restored user memory prefills the You step with its name, language and theme", async () => {
    vi.mocked(listBackup).mockResolvedValue([
      {
        branch: "user",
        kind: "user",
        name: "",
        updated: "2026-11-20T10:00:00Z",
      },
    ] as never);
    vi.mocked(restoreBackup).mockResolvedValue({ user: true, projects: [] });
    vi.mocked(fetchAppSettings).mockResolvedValue({
      identity: { name: "Grace", language: "it", theme: "dark" },
    } as never);
    renderOnboarding();
    fireEvent.click(screen.getByRole("tab", { name: "Yes, restore it" }));
    fireEvent.change(screen.getByLabelText("Backup repository"), {
      target: { value: "git@x:me/mem.git" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    fireEvent.click(
      await screen.findByRole("button", { name: "Restore and continue" })
    );
    await waitFor(() => expect(restoreBackup).toHaveBeenCalled());
    await waitFor(() => expect(fetchAppSettings).toHaveBeenCalled());
    fireEvent.click(await screen.findByRole("button", { name: /Next|Avanti/ }));
    expect(
      (await screen.findByPlaceholderText("Il tuo nome")) as HTMLInputElement
    ).toHaveProperty("value", "Grace");
    expect(window.localStorage.getItem("chassis.theme")).toBe("dark");
  });

  it("step 2 only selects: all unchecked, Next waits for the detection and a choice, no call on a click", async () => {
    let release: (rows: typeof HARNESSES) => void = () => {};
    vi.mocked(listHarnesses).mockReturnValueOnce(
      new Promise((resolve) => (release = resolve))
    );
    renderOnboarding();
    await toStep(3);
    // while the agents are looked for: a spinner and Next disabled
    expect(screen.getByText("Looking for your agents…")).toBeTruthy();
    const next = () =>
      screen.getByRole("button", { name: "Next" }) as HTMLButtonElement;
    expect(next().disabled).toBe(true);
    release(HARNESSES);
    await screen.findByText("Not installed");
    const rows = screen.getAllByRole("listitem");
    expect(within(rows[0]).getByText("Ready")).toBeTruthy();
    expect(within(rows[1]).getByText("To connect")).toBeTruthy();
    expect(within(rows[1]).getByText("codex login")).toBeTruthy();
    expect(
      within(rows[2]).getByRole("link", { name: "How to install" })
    ).toBeTruthy();
    // every agent starts unchecked, the built-in Claude Pro included; no model selects here
    const boxes = screen.getAllByRole("checkbox") as HTMLInputElement[];
    expect(boxes.map((box) => box.checked)).toEqual([false, false, false]);
    expect(boxes.map((box) => box.disabled)).toEqual([false, true, true]);
    expect(screen.queryByRole("button", { name: /Model/ })).toBeNull();
    expect(next().disabled).toBe(true);
    expect(screen.getByText(/Check the agents you want to use/)).toBeTruthy();
    fireEvent.click(boxes[0]);
    expect(next().disabled).toBe(false);
    expect(checkConnection).not.toHaveBeenCalled();
    expect(saveConnection).not.toHaveBeenCalled();
    expect(removeConnection).not.toHaveBeenCalled();
  });

  it("Next links the checked agent (spinner, then a check), drops the unchecked one, then moves on", async () => {
    vi.mocked(listHarnesses).mockResolvedValue(
      HARNESSES.map((row) =>
        row.id === "codex" ? { ...row, login_state: "ok" } : row
      )
    );
    let finish: (value: never) => void = () => {};
    vi.mocked(checkConnection).mockReturnValue(
      new Promise((resolve) => (finish = resolve as never))
    );
    renderOnboarding();
    await toStep(3);
    await screen.findByText("Not installed");
    // Codex is signed in: it can be checked; Claude Pro (built-in, enabled) is left unchecked
    fireEvent.click(screen.getByRole("checkbox", { name: "Codex" }));
    expect(saveConnection).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    await screen.findByText("Linking…");
    await waitFor(() =>
      expect(removeConnection).toHaveBeenCalledWith("claude-pro")
    );
    expect(checkConnection).toHaveBeenCalledWith("codex");
    finish({
      ok: true,
      id: "codex",
      label: "Codex",
      harness: "codex",
      models: ["gpt-5"],
    } as never);
    await waitFor(() =>
      expect(saveConnection).toHaveBeenCalledWith({
        id: "codex",
        harness: "codex",
        label: "Codex",
        models: ["gpt-5"],
      })
    );
    await screen.findByText("Models", {}, { timeout: 4000 });
    expect(saveConnection).toHaveBeenCalledTimes(1);
  });

  it("an agent whose login expired cannot be checked and says how to sign in again", async () => {
    vi.mocked(listHarnesses).mockResolvedValue(
      HARNESSES.map((row) =>
        row.id === "claude-code"
          ? {
              ...row,
              login_state: "expired",
              login_expires: "2026-11-23T10:00:00Z",
              login_hint: "claude auth login",
            }
          : row
      )
    );
    renderOnboarding();
    await toStep(3);
    await screen.findByText("Not installed");
    const row = screen.getAllByRole("listitem")[0];
    expect(within(row).getByText("Login expired")).toBeTruthy();
    expect(within(row).getByText("claude auth login")).toBeTruthy();
    expect(
      (within(row).getByRole("checkbox") as HTMLInputElement).disabled
    ).toBe(true);
  });

  it("a connection on its own server can be checked even when the agent's login is gone", async () => {
    vi.mocked(listHarnesses).mockResolvedValue(
      HARNESSES.map((row) =>
        row.id === "claude-code" ? { ...row, login_state: "signed_out" } : row
      )
    );
    renderOnboarding({
      connections: [
        {
          ...CLAUDE,
          endpoint: "https://gateway.example.test/anthropic",
          secret_source: "env",
        },
      ],
    });
    await toStep(3);
    await screen.findByText("Not installed");
    const row = screen.getAllByRole("listitem")[0];
    expect(
      (within(row).getByRole("checkbox") as HTMLInputElement).disabled
    ).toBe(false);
    // the row says what chassis runs, not the subscription login it does not need
    expect(
      within(row).getByText("Installed and connected · Claude Pro")
    ).toBeTruthy();
  });

  it("a link that fails stays on the step with the error on its row", async () => {
    vi.mocked(listHarnesses).mockResolvedValue(
      HARNESSES.map((row) =>
        row.id === "codex" ? { ...row, login_state: "ok" } : row
      )
    );
    vi.mocked(checkConnection).mockResolvedValue({
      ok: false,
      error: "Codex does not answer",
    } as never);
    renderOnboarding();
    await toStep(3);
    await screen.findByText("Not installed");
    fireEvent.click(screen.getByRole("checkbox", { name: "Codex" }));
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(await screen.findByText("Codex does not answer")).toBeTruthy();
    expect(screen.getByText("Agents")).toBeTruthy();
    expect(saveConnection).not.toHaveBeenCalled();
  });

  it("step 4 asks for the conversation model and the notes model, both empty, and writes both", async () => {
    renderOnboarding({
      connections: [{ ...CLAUDE, models: ["opus", "sonnet"] }],
    });
    await toStep(4);
    const next = () =>
      screen.getByRole("button", { name: "Next" }) as HTMLButtonElement;
    for (const name of [
      "Conversations: Agent",
      "Conversations: Model",
      "Automatic memory notes: Agent",
      "Automatic memory notes: Model",
    ]) {
      expect(screen.getByRole("button", { name }).textContent).toBe("Choose…");
    }
    expect(next().disabled).toBe(true);
    await pick("Conversations: Agent", "Claude Pro");
    await pick("Conversations: Model", "opus");
    expect(next().disabled).toBe(true); // the notes are required too
    await pick("Automatic memory notes: Agent", "Claude Pro");
    await pick("Automatic memory notes: Model", "sonnet");
    fireEvent.click(next());
    await waitFor(() =>
      expect(saveConnection).toHaveBeenCalledWith({
        id: "claude-pro",
        default_model: "opus",
      })
    );
    expect(putAppSettings).toHaveBeenCalledWith({
      memory: {
        extraction_connection: "claude-pro",
        extraction_model: "sonnet",
      },
    });
    expect(await screen.findByText("First project")).toBeTruthy();
  });

  it("step 4 says the login is not valid instead of listing the saved models", async () => {
    renderOnboarding({
      connections: [
        {
          ...CLAUDE,
          models: [],
          login_state: "expired",
          login_hint: "claude auth login",
        },
      ],
    });
    await toStep(4);
    await pick("Conversations: Agent", "Claude Pro");
    const message = await screen.findByText(/Login not valid/);
    expect(message.textContent).toContain("Claude Code");
    expect(screen.getByText(/claude auth login/)).toBeTruthy();
    expect(
      screen.queryByRole("button", { name: "Conversations: Model" })
    ).toBeNull();
  });

  it("step 4 with no agent connected says where to choose one and Next goes on to Done", async () => {
    vi.mocked(listHarnesses).mockResolvedValue([]);
    const { onFinished } = renderOnboarding({ connections: [] });
    await leaveMemory();
    fireEvent.change(await screen.findByPlaceholderText("Your name"), {
      target: { value: "Ada" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    await screen.findByText("Agents");
    // nothing to check and nothing to link: the step goes on at once
    await waitFor(() =>
      expect(
        (screen.getByRole("button", { name: "Next" }) as HTMLButtonElement)
          .disabled
      ).toBe(false)
    );
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    await screen.findByText("Models", {}, { timeout: 4000 });

    const next = screen.getByRole("button", {
      name: "Next",
    }) as HTMLButtonElement;
    expect(
      screen.getByText(/choose the agent and the model later in Settings/)
    ).toBeTruthy();
    expect(
      screen.queryByRole("button", { name: "Conversations: Agent" })
    ).toBeNull();
    expect(next.disabled).toBe(false);
    fireEvent.click(next);
    expect(await screen.findByText("First project")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "I'll add it later" }));
    expect(await screen.findByText("Step 6 of 6")).toBeTruthy();
    expect(screen.getByText(/No agent ready yet/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Start" }));
    await waitFor(() =>
      expect(putAppSettings).toHaveBeenCalledWith({ onboarded: true })
    );
    expect(saveConnection).not.toHaveBeenCalled();
    expect(onFinished).toHaveBeenCalled();
  });

  it("step 3 offers a backup repository, or the restore when the answer is yes", async () => {
    renderOnboarding();
    await toStep(1);
    expect(screen.getByText("User memory")).toBeTruthy();
    fireEvent.change(screen.getByPlaceholderText(/chassis-memory/), {
      target: { value: "git@x:me/mem.git" },
    });
    fireEvent.click(screen.getByRole("tab", { name: "Yes, restore it" }));
    expect(screen.getByRole("button", { name: "Search" })).toBeTruthy();
    expect(
      screen.getByRole("button", { name: "Restore and continue" })
    ).toBeTruthy();
    fireEvent.click(
      screen.getByRole("tab", { name: "No, I start from scratch" })
    );
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    await waitFor(() =>
      expect(putAppSettings).toHaveBeenCalledWith({
        memory: { backup: "git@x:me/mem.git" },
      })
    );
  });

  it("step 3 checks the backup repository before Next: HTTPS or SSH by the pasted address, a failure blocks", async () => {
    vi.mocked(checkBackup).mockResolvedValue({
      ok: false,
      reason: "not_found",
    });
    renderOnboarding();
    await toStep(1);
    expect(
      screen.getByPlaceholderText("https://github.com/you/chassis-memory.git")
    ).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "SSH" }));
    const input = screen.getByPlaceholderText(
      "git@github.com:you/chassis-memory.git"
    );
    fireEvent.change(input, {
      target: { value: "https://github.com/me/mem.git" },
    });
    // a pasted address picks its own tab
    expect(
      screen.getByRole("tab", { name: "HTTPS" }).getAttribute("aria-selected")
    ).toBe("true");
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(await screen.findByText("Something went wrong")).toBeTruthy();
    expect(screen.getByText(/No repository at this address/)).toBeTruthy();
    expect(putAppSettings).not.toHaveBeenCalledWith({
      memory: { backup: "https://github.com/me/mem.git" },
    });
    // Try again brings back the step, the address still filled in; the next check passes.
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(
      (
        screen.getByPlaceholderText(
          "https://github.com/you/chassis-memory.git"
        ) as HTMLInputElement
      ).value
    ).toBe("https://github.com/me/mem.git");
    vi.mocked(checkBackup).mockResolvedValue({ ok: true });
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    await waitFor(() =>
      expect(putAppSettings).toHaveBeenCalledWith({
        memory: { backup: "https://github.com/me/mem.git" },
      })
    );
  });

  it("step 3 with an empty field skips the check", async () => {
    renderOnboarding();
    await toStep(1);
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(checkBackup).not.toHaveBeenCalled();
  });

  it("step 4 adds the folder with the suggested defaults; step 5 reads the project when it has files", async () => {
    vi.mocked(planInit).mockResolvedValue({
      root: "/w/app",
      meta: "/w/app/.chassis",
      repair: false,
      broad: false,
      warnings: [],
      steps: [],
      changes: 3,
      has_material: true,
      needs_conventions: true,
      defaults_git: { merge: "no-ff" },
      suggested_checks: [{ repo: ".", cmd: "make test" }],
    });
    vi.mocked(addProject).mockResolvedValue({
      id: "app-1",
      name: "app",
    } as never);
    renderOnboarding();
    await toStep(5);
    fireEvent.change(screen.getByLabelText("Project folder"), {
      target: { value: "/w/app" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Check git" }));
    await screen.findByText(/Git repo found/);
    fireEvent.click(screen.getByRole("button", { name: "Trust" }));
    fireEvent.click(screen.getByRole("button", { name: "Add project" }));
    await waitFor(() =>
      expect(addProject).toHaveBeenCalledWith(
        "/w/app",
        expect.objectContaining({
          git: { merge: "no-ff" },
          checks: [{ repo: ".", cmd: "make test" }],
        })
      )
    );
    expect(await screen.findByText("Step 6 of 6")).toBeTruthy();
    expect(screen.getByText("Project app added")).toBeTruthy();
    // no editable first message any more: a suggestion with a switch, on by default
    expect(
      screen.queryByLabelText("A first message for the orchestrator")
    ).toBeNull();
    expect(
      screen.getByText(/We suggest extracting the context of app/)
    ).toBeTruthy();
    const suggest = screen.getByRole("switch");
    expect(suggest.getAttribute("aria-checked")).toBe("true");
    fireEvent.click(screen.getByRole("button", { name: "Open the project" }));
    // the project home, its composer holding the message (the home's own draft); no session
    await waitFor(() => expect(openProject).toHaveBeenCalledWith("app-1"));
    expect(window.localStorage.getItem("chassis.draft.app-1.home")).toMatch(
      /^Extract the context of this project for chassis\./
    );
    expect(createSession).not.toHaveBeenCalled();
    expect(putAppSettings).toHaveBeenCalledWith({ onboarded: true });
  });

  it("step 5 adds the folder with the memory chosen from the backup", async () => {
    vi.mocked(planInit).mockResolvedValue({
      root: "/w/app",
      meta: "/w/app/.chassis",
      repair: false,
      broad: false,
      warnings: [],
      steps: [],
      changes: 3,
      has_material: false,
      needs_conventions: false,
    });
    vi.mocked(addProject).mockResolvedValue({
      id: "app-3",
      name: "app",
      context_written: true,
    } as never);
    vi.mocked(fetchBackup).mockResolvedValue({
      backup: "git@example.com:me/chassis-memory.git",
      backup_dir: "",
      export_name: "x.bundle",
      stores: [],
      registered: [],
      restorable: [],
    } as never);
    vi.mocked(listBackup).mockResolvedValue([
      {
        branch: "project/shop-1",
        kind: "project",
        id: "shop-1",
        name: "shop",
        updated: "2026-11-26T10:00:00+00:00",
      },
    ] as never);
    renderOnboarding();
    await toStep(5);
    fireEvent.change(screen.getByLabelText("Project folder"), {
      target: { value: "/w/app" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Check git" }));
    await screen.findByText(/Git repo found/);
    fireEvent.click(screen.getByRole("button", { name: "Import memory" }));
    fireEvent.click(await screen.findByRole("option", { name: /shop ·/ }));
    fireEvent.click(screen.getByRole("button", { name: "Trust" }));
    fireEvent.click(screen.getByRole("button", { name: "Add project" }));
    await waitFor(() =>
      expect(addProject).toHaveBeenCalledWith(
        "/w/app",
        expect.objectContaining({ restore: "project/shop-1" })
      )
    );
  });

  it("step 5 offers the memory for a folder that already has .chassis, after the explicit yes", async () => {
    vi.mocked(planInit).mockResolvedValue({
      root: "/w/app",
      meta: "/w/app/.chassis",
      repair: true,
      has_memory: true,
      broad: false,
      warnings: [],
      steps: [],
      changes: 0,
      has_material: true,
      needs_conventions: false,
      memory_has_content: true,
    });
    vi.mocked(addProject).mockResolvedValue({
      id: "app-4",
      name: "app",
      context_written: true,
    } as never);
    vi.mocked(fetchBackup).mockResolvedValue({
      backup: "git@example.com:me/chassis-memory.git",
      backup_dir: "",
      export_name: "x.bundle",
      stores: [],
      registered: [],
      restorable: [],
    } as never);
    vi.mocked(listBackup).mockResolvedValue([
      {
        branch: "project/shop-1",
        kind: "project",
        id: "shop-1",
        name: "shop",
        updated: "2026-11-26T10:00:00+00:00",
      },
    ] as never);
    renderOnboarding();
    await toStep(5);
    fireEvent.change(screen.getByLabelText("Project folder"), {
      target: { value: "/w/app" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Check git" }));
    await screen.findByText(/Already set up with chassis/);
    const picker = screen.getByRole("button", { name: "Import memory" });
    await waitFor(() => expect(picker.hasAttribute("disabled")).toBe(false));
    fireEvent.click(picker);
    fireEvent.click(await screen.findByRole("option", { name: /shop ·/ }));

    expect(screen.getByText(/memory has content/)).toBeTruthy();
    // not before the explicit yes
    expect(
      (screen.getByRole("button", { name: "Add project" }) as HTMLButtonElement)
        .disabled
    ).toBe(true);
    fireEvent.click(screen.getByLabelText("Replace this folder's memory"));
    fireEvent.click(screen.getByRole("button", { name: "Trust" }));
    fireEvent.click(screen.getByRole("button", { name: "Add project" }));

    await waitFor(() =>
      expect(addProject).toHaveBeenCalledWith(
        "/w/app",
        expect.objectContaining({
          restore: "project/shop-1",
          confirm: true,
        })
      )
    );
  });

  it("step 5 with a hand-made memory keeps it as the first option, asks before replacing it, and changing the folder clears the trust choice", async () => {
    const handPlan = (root: string) => ({
      root,
      meta: `${root}/.chassis`,
      repair: false,
      has_memory: true,
      broad: false,
      warnings: [],
      steps: [],
      changes: 1,
      has_material: true,
      needs_conventions: false,
      memory_has_content: true,
    });
    vi.mocked(planInit)
      .mockResolvedValueOnce(handPlan("/w/hand") as never)
      .mockResolvedValueOnce(handPlan("/w/other") as never);
    vi.mocked(addProject).mockResolvedValue({
      id: "hand-1",
      name: "hand",
      context_written: true,
    } as never);
    vi.mocked(fetchBackup).mockResolvedValue({
      backup: "git@example.com:me/chassis-memory.git",
      backup_dir: "",
      export_name: "x.bundle",
      stores: [],
      registered: [],
      restorable: [],
    } as never);
    vi.mocked(listBackup).mockResolvedValue([
      {
        branch: "project/shop-1",
        kind: "project",
        id: "shop-1",
        name: "shop",
        updated: "2026-11-26T10:00:00+00:00",
      },
    ] as never);
    renderOnboarding();
    await toStep(5);
    fireEvent.change(screen.getByLabelText("Project folder"), {
      target: { value: "/w/hand" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Check git" }));
    await screen.findByText(/Git repo found.*\/w\/hand/);
    expect(
      await screen.findByText(
        "This folder already has a memory: it stays as it is unless you choose another one here."
      )
    ).toBeTruthy();
    const picker = await screen.findByRole("button", {
      name: "Import memory",
    });
    await waitFor(() => expect(picker.hasAttribute("disabled")).toBe(false));
    fireEvent.click(picker);
    expect(
      screen.queryByRole("option", { name: /None — start from scratch/ })
    ).toBeNull();
    expect(
      screen.getByRole("option", { name: "Keep this folder's memory" })
    ).toBeTruthy();
    fireEvent.click(await screen.findByRole("option", { name: /shop ·/ }));

    expect(screen.getByText(/memory has content/)).toBeTruthy();
    fireEvent.click(screen.getByLabelText("Replace this folder's memory"));
    fireEvent.click(screen.getByRole("button", { name: "Trust" }));
    expect(
      screen.getByRole("button", { name: "Trust" }).getAttribute("aria-pressed")
    ).toBe("true");
    const trustStatus = () =>
      screen
        .getAllByRole("status")
        .find((item) => item.classList.contains("trust-step__status"))
        ?.textContent ?? "";
    expect(trustStatus()).toBe("This project will be trusted.");
    const add = () =>
      screen.getByRole("button", { name: "Add project" }) as HTMLButtonElement;
    expect(add().disabled).toBe(false);

    fireEvent.change(screen.getByLabelText("Project folder"), {
      target: { value: "/w/other" },
    });
    expect(add().disabled).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Check git" }));
    await screen.findByText(/Git repo found.*\/w\/other/);
    expect(
      screen.getByRole("button", { name: "Trust" }).getAttribute("aria-pressed")
    ).toBe("false");
    expect(trustStatus()).toBe("");
    expect(add().disabled).toBe(true);
  });

  it("step 5 says a folder keeps its hand-made memory even without a backup menu", async () => {
    vi.mocked(planInit).mockResolvedValue({
      root: "/w/hand",
      meta: "/w/hand/.chassis",
      repair: false,
      has_memory: true,
      broad: false,
      warnings: [],
      steps: [],
      changes: 1,
      has_material: true,
      needs_conventions: false,
      memory_has_content: true,
    });
    renderOnboarding();
    await toStep(5);
    fireEvent.change(screen.getByLabelText("Project folder"), {
      target: { value: "/w/hand" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Check git" }));

    expect(
      await screen.findByText(
        "This folder already has a memory: it stays as it is."
      )
    ).toBeTruthy();
    await waitFor(() => expect(fetchBackup).toHaveBeenCalled());
    expect(screen.queryByRole("button", { name: "Import memory" })).toBeNull();
    expect(
      screen.queryByText(
        "This folder already has a memory: it stays as it is unless you choose another one here."
      )
    ).toBeNull();
  });

  describe("repos side by side", () => {
    const planOf = (root: string) => ({
      root,
      meta: `${root}/.chassis`,
      repair: false,
      broad: false,
      warnings: [],
      steps: [],
      changes: 1,
      has_material: true,
      needs_conventions: false,
    });

    async function addFrom(folder: string, root: string) {
      vi.mocked(planInit).mockResolvedValue(planOf(root));
      vi.mocked(addProject).mockResolvedValue({
        id: "p-1",
        name: "p",
      } as never);
      renderOnboarding();
      await toStep(5);
      fireEvent.change(screen.getByLabelText("Project folder"), {
        target: { value: folder },
      });
      fireEvent.click(screen.getByRole("button", { name: "Check git" }));
      await screen.findByText(/Git repo found/);
      fireEvent.click(screen.getByRole("button", { name: "Trust" }));
      fireEvent.click(screen.getByRole("button", { name: "Add project" }));
      expect(await screen.findByText("Step 6 of 6")).toBeTruthy();
    }

    it("adds the picked repo at once: no question, nothing about its siblings", async () => {
      await addFrom("/w/projects/petclinic", "/w/projects/petclinic");
      expect(addProject).toHaveBeenCalledWith(
        "/w/projects/petclinic",
        expect.not.objectContaining({ rootChoice: expect.anything() })
      );
    });

    it("adds the parent folder as one project of several repos", async () => {
      await addFrom("/w/projects", "/w/projects");
      expect(addProject).toHaveBeenCalledWith("/w/projects", expect.anything());
    });
  });

  it("an already registered folder is the first project: Next goes to Ready with it, nothing is added", async () => {
    vi.mocked(planInit).mockResolvedValue({
      root: "/w/shop",
      meta: "/w/shop/.chassis",
      repair: true,
      broad: false,
      warnings: [],
      steps: [],
      changes: 0,
      has_material: true,
      already_registered: { id: "shop-1", name: "shop" },
    });
    vi.mocked(addProject).mockClear();
    vi.mocked(openProject).mockClear();
    vi.mocked(fetchProjects).mockResolvedValue([
      {
        id: "shop-1",
        name: "shop",
        path: "/w/shop",
        available: true,
        context_written: true,
      },
    ]);
    renderOnboarding();
    await toStep(5);
    fireEvent.change(screen.getByLabelText("Project folder"), {
      target: { value: "/w/shop" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Check git" }));
    expect(await screen.findByText("Already added: shop")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Open project" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Use it" }));
    expect(await screen.findByText("Step 6 of 6")).toBeTruthy();
    expect(screen.getByText("Project shop added")).toBeTruthy();
    // its context is written: no extraction offered, no message drafted
    expect(screen.queryByRole("switch")).toBeNull();
    expect(screen.getByText(/already has its context/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Open the project" }));
    await waitFor(() => expect(openProject).toHaveBeenCalledWith("shop-1"));
    expect(window.localStorage.getItem("chassis.draft.shop-1.home")).toBeNull();
    expect(addProject).not.toHaveBeenCalled();
  });

  it("Ready with the context written offers no extraction and drafts no message", async () => {
    vi.mocked(planInit).mockResolvedValue({
      root: "/w/done",
      meta: "/w/done/.chassis",
      repair: false,
      broad: false,
      warnings: [],
      steps: [],
      changes: 0,
      has_material: true,
      needs_conventions: false,
    });
    vi.mocked(addProject).mockResolvedValue({
      id: "done-1",
      name: "done",
      context_written: true,
    } as never);
    window.localStorage.clear();
    vi.mocked(openProject).mockClear();
    renderOnboarding();
    await toStep(5);
    fireEvent.change(screen.getByLabelText("Project folder"), {
      target: { value: "/w/done" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Check git" }));
    fireEvent.click(await screen.findByRole("button", { name: "Trust" }));
    fireEvent.click(await screen.findByRole("button", { name: "Add project" }));
    await screen.findByText("Step 6 of 6");
    expect(screen.queryByRole("switch")).toBeNull();
    expect(screen.queryByText(/We suggest extracting the context/)).toBeNull();
    expect(screen.getByText(/already has its context/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Open the project" }));
    await waitFor(() => expect(openProject).toHaveBeenCalledWith("done-1"));
    expect(window.localStorage.getItem("chassis.draft.done-1.home")).toBeNull();
  });

  it("with the suggestion off the project just opens", async () => {
    vi.mocked(planInit).mockResolvedValue({
      root: "/w/app",
      meta: "/w/app/.chassis",
      repair: false,
      broad: false,
      warnings: [],
      steps: [],
      changes: 0,
      has_material: false,
      needs_conventions: false,
      defaults_git: {},
      suggested_checks: [],
    });
    vi.mocked(addProject).mockResolvedValue({
      id: "app-2",
      name: "app",
    } as never);
    window.localStorage.clear();
    vi.mocked(openProject).mockClear();
    renderOnboarding();
    await toStep(5);
    fireEvent.change(screen.getByLabelText("Project folder"), {
      target: { value: "/w/app" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Check git" }));
    fireEvent.click(await screen.findByRole("button", { name: "Trust" }));
    fireEvent.click(await screen.findByRole("button", { name: "Add project" }));
    await screen.findByText("Step 6 of 6");
    fireEvent.click(screen.getByRole("switch"));
    fireEvent.click(screen.getByRole("button", { name: "Open the project" }));
    await waitFor(() => expect(openProject).toHaveBeenCalledWith("app-2"));
    expect(window.localStorage.getItem("chassis.draft.app-2.home")).toBeNull();
  });

  it("step 5 asks about the vision for an empty project, and with no project just starts", async () => {
    renderOnboarding();
    await toStep(5);
    fireEvent.click(screen.getByRole("button", { name: "I'll add it later" }));
    expect(await screen.findByText(/No project yet/)).toBeTruthy();
    expect(
      screen.queryByLabelText("A first message for the orchestrator")
    ).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Start" }));
    await waitFor(() =>
      expect(putAppSettings).toHaveBeenCalledWith({ onboarded: true })
    );
  });

  it("writes the summary in the singular for one agent and the language in lower case in Italian", async () => {
    await setLanguage("it");
    renderOnboarding();
    fireEvent.click(screen.getByRole("button", { name: "Avanti" }));
    // The memory is created first: the progress view's own Avanti is the one that moves on.
    fireEvent.click(await screen.findByRole("button", { name: "Avanti" }));
    await screen.findByText("Passo 2 di 6");
    fireEvent.click(screen.getByRole("button", { name: "Salta per ora" }));
    await screen.findByText("Passo 3 di 6");
    fireEvent.click(
      await screen.findByRole("checkbox", { name: "Claude Code" })
    );
    fireEvent.click(screen.getByRole("button", { name: "Avanti" }));
    await screen.findByText("Passo 4 di 6", {}, { timeout: 4000 });
    await pick("Conversazioni: Agente", "Claude Pro");
    await pick("Conversazioni: Modello", "opus");
    await pick("Note automatiche di memoria: Agente", "Claude Pro");
    await pick("Note automatiche di memoria: Modello", "sonnet");
    fireEvent.click(screen.getByRole("button", { name: "Avanti" }));
    await screen.findByText("Passo 5 di 6");
    fireEvent.click(screen.getByRole("button", { name: "Lo aggiungo dopo" }));
    expect(
      await screen.findByText("Memoria utente creata, in italiano")
    ).toBeTruthy();
    expect(screen.getByText(/Claude Pro pronto · predefinito/)).toBeTruthy();
    expect(
      screen.getByText("Note automatiche di Claude Pro, sonnet")
    ).toBeTruthy();
  });
});

describe("ProjectStep's trust", () => {
  const plan = (extra: Record<string, unknown> = {}) => ({
    root: "/w/app",
    meta: "/w/app/.chassis",
    repair: false,
    broad: false,
    warnings: [],
    steps: [],
    changes: 1,
    has_material: false,
    needs_conventions: false,
    ...extra,
  });

  it("sends the trust choice only when the person made it", async () => {
    vi.mocked(planInit).mockResolvedValue(plan() as never);
    vi.mocked(addProject).mockResolvedValue({
      id: "app-1",
      name: "app",
    } as never);
    renderOnboarding();
    await toStep(5);
    fireEvent.change(screen.getByLabelText("Project folder"), {
      target: { value: "/w/app" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Check git" }));
    await screen.findByText(/Git repo found/);

    const add = screen.getByRole("button", {
      name: "Add project",
    }) as HTMLButtonElement;
    expect(add.disabled).toBe(true); // no choice, nothing to send

    fireEvent.click(screen.getByRole("button", { name: "Keep restricted" }));
    fireEvent.click(add);

    await waitFor(() =>
      expect(addProject).toHaveBeenCalledWith(
        "/w/app",
        expect.objectContaining({ trusted: false })
      )
    );
  });

  it("opens an already registered project without asking for trust", async () => {
    vi.mocked(planInit).mockResolvedValue(
      plan({
        repair: true,
        already_registered: { id: "app-1", name: "app" },
      }) as never
    );
    vi.mocked(fetchProjects).mockResolvedValue([
      {
        id: "app-1",
        name: "app",
        path: "/w/app",
        available: true,
        trusted: true,
      },
    ] as never);
    renderOnboarding();
    await toStep(5);
    fireEvent.change(screen.getByLabelText("Project folder"), {
      target: { value: "/w/app" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Check git" }));
    await screen.findByText("Already added: app");

    const add = screen.getByRole("button", {
      name: "Use it",
    }) as HTMLButtonElement;
    expect(add.disabled).toBe(false);
    fireEvent.click(add);

    await waitFor(() => expect(screen.getByText("Step 6 of 6")).toBeTruthy());
    expect(addProject).not.toHaveBeenCalled();
  });
});
