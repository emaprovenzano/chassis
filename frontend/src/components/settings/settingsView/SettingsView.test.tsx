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
import {
  listHarnesses,
  saveConnection,
  removeConnection,
  connectionSecretStatus,
  setConnectionSecret,
} from "@/api/SessionsApi";
import type {
  AppSettingsData,
  ConnectionInfo,
  Settings,
} from "@/globals/ts/types/ResInterfaces";
import {
  getProjectSettings,
  putProjectSettings,
  putSettings,
} from "@/api/SettingsApi";
import { fetchAppSettings, putAppSettings } from "@/api/ProjectsApi";
import {
  checkBackup,
  downloadBackup,
  fetchBackup,
  fetchRemote,
  fetchSync,
  pushBackup,
  pushStore,
} from "@/api/MemoryApi";
import { fetchWorkingSessions, shutdownServer } from "@/api/ServerApi";
import { setLanguage } from "@/libs/lang/i18n";
import { pickOption, selectText, selectTrigger } from "@/testing/select";
import { saveAppSetting } from "@/services/AppSettingsService";
import { fetchProject } from "@/services/ProjectService";
import SettingsView from "./SettingsView";

vi.mock("@/api/SettingsApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/api/SettingsApi")>()),
  putSettings: vi.fn(),
  getProjectSettings: vi.fn(),
  putProjectSettings: vi.fn(),
}));
vi.mock("@/api/ProjectsApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/api/ProjectsApi")>()),
  fetchAppSettings: vi.fn(),
  putAppSettings: vi.fn(),
}));
vi.mock("@/api/MemoryApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/api/MemoryApi")>()),
  fetchSync: vi.fn(),
  fetchRemote: vi.fn(),
  pushStore: vi.fn(),
  fetchBackup: vi.fn(),
  pushBackup: vi.fn(),
  checkBackup: vi.fn(),
  downloadBackup: vi.fn(),
}));
vi.mock("@/api/SessionsApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/api/SessionsApi")>()),
  listHarnesses: vi.fn().mockResolvedValue([]),
  checkConnection: vi.fn(),
  saveConnection: vi.fn(),
  setConnectionSecret: vi.fn(),
  removeConnection: vi.fn(),
  connectionSecretStatus: vi.fn().mockResolvedValue({ ok: true, error: null }),
}));
vi.mock("@/api/ServerApi", () => ({
  shutdownServer: vi.fn(),
  fetchWorkingSessions: vi.fn(),
}));
vi.mock("@/services/AppSettingsService", () => ({ saveAppSetting: vi.fn() }));
vi.mock("@/services/ProjectService", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/services/ProjectService")>()),
  fetchProject: vi.fn(),
}));
vi.mock("@/components/globals/usagePanel/UsagePanel", () => ({
  default: () => <div>usage</div>,
}));

const mockedPut = vi.mocked(putSettings);
const mockedProject = vi.mocked(putProjectSettings);
const mockedApp = vi.mocked(putAppSettings);

const CONNECTIONS: ConnectionInfo[] = [
  {
    id: "claude-pro",
    label: "Claude Pro",
    harness: "claude-code",
    harness_label: "Claude Code",
    models: ["opus", "sonnet", "haiku"],
    available: true,
    reason: null,
  },
  {
    id: "deepseek",
    label: "DeepSeek",
    harness: "claude-code",
    harness_label: "Claude Code",
    models: ["deepseek-v4-flash"],
    available: false,
    reason: "no key",
  },
];

const KEYED_CONNECTION: ConnectionInfo = {
  id: "ds-key",
  label: "DeepSeek key",
  harness: "claude-code",
  harness_label: "Claude Code",
  models: ["deepseek-v4.1-flash"],
  available: true,
  reason: null,
  endpoint: "https://api.deepseek.com/anthropic",
  secret_source: "keyring",
};

const COMMAND_CONNECTION: ConnectionInfo = {
  ...KEYED_CONNECTION,
  id: "ds-cmd",
  label: "Gateway",
  secret_source: "command",
  secret_command: "printenv GATEWAY_KEY",
};

const ACP_CONNECTION: ConnectionInfo = {
  id: "opencode",
  label: "OpenCode",
  harness: "opencode",
  harness_label: "OpenCode",
  models: ["opencode-go/deepseek-v4.1-flash"],
  available: true,
  reason: null,
  capabilities: {
    fork: false,
    write_guard: "policy",
    resume: true,
    mcp_http: true,
    system_prompt: false,
    modes: [],
    permission_modes: ["default", "auto"],
    auto_review: false,
  },
  harness_verified: false,
  harness_installed: true,
  docs_url: "https://opencode.ai/docs/acp/",
};

const SETTINGS: Settings = {};

beforeEach(() => {
  mockedPut.mockReset();
  mockedProject.mockReset();
  mockedApp.mockReset();
  vi.mocked(fetchProject).mockReset().mockResolvedValue({
    name: "demo",
    root: "/work/demo",
    meta_dir: "/work/demo/.chassis",
  });
  vi.mocked(fetchRemote).mockReset().mockResolvedValue({
    ok: false,
    error: "no remote",
    ahead: null,
    behind: null,
  });
  vi.mocked(getProjectSettings)
    .mockReset()
    .mockResolvedValue({ git: {}, checks: [], channels: { loop_limit: 20 } });
  vi.mocked(fetchBackup).mockReset().mockResolvedValue({
    backup: "",
    backup_dir: "",
    export_name: "",
    stores: [],
    restorable: [],
    registered: [],
  });
  vi.mocked(pushBackup).mockReset();
  vi.mocked(checkBackup).mockReset().mockResolvedValue({ ok: true });
  vi.mocked(fetchWorkingSessions)
    .mockReset()
    .mockResolvedValue({ sessions: [], state_dir: "/state" });
  vi.mocked(fetchSync).mockReset().mockResolvedValue({
    user: null,
    push: "manual",
    backup: "",
    projects: {},
  });
  vi.mocked(fetchAppSettings)
    .mockReset()
    .mockResolvedValue({
      language: "en",
      user_name: "Ada",
      memory: { remote: "", push: "manual" },
      defaults_git: {},
    });
});

afterEach(() => {
  cleanup();
  void setLanguage("en");
});

function openSection(name: string) {
  fireEvent.click(
    within(
      screen.getByRole("navigation", { name: "Settings sections" })
    ).getByRole("button", { name })
  );
}

/** The one footer of the settings modal: the buttons of the open section, nothing else. */
function foot(): HTMLElement | null {
  return document.querySelector(
    ".settings-modal > .settings-main > .modal-acts"
  );
}

describe("SettingsView sections", () => {
  it("reads the project's data as soon as it opens, before Progetto is chosen", async () => {
    render(
      <SettingsView
        settings={SETTINGS}
        connections={CONNECTIONS}
        onSaved={vi.fn()}
        onClose={vi.fn()}
        projectName="demo"
      />
    );

    await waitFor(() => expect(fetchProject).toHaveBeenCalledTimes(1));
    expect(fetchBackup).toHaveBeenCalled();
    expect(getProjectSettings).toHaveBeenCalled();
  });

  it("lists the app settings and the project ones in the new order", () => {
    render(
      <SettingsView
        settings={SETTINGS}
        connections={CONNECTIONS}
        onSaved={vi.fn()}
        onClose={vi.fn()}
        projectName="demo"
      />
    );
    const nav = screen.getByRole("navigation", { name: "Settings sections" });
    const app = within(within(nav).getByRole("group", { name: "chassis" }));
    const project = within(
      within(nav).getByRole("group", { name: "Project · demo" })
    );

    expect(app.getAllByRole("button").map((item) => item.textContent)).toEqual([
      "Profile",
      "Providers",
      "Agents",
      "Memory",
      "Usage",
      "System",
    ]);
    // only the action inside Server is red, never the menu entry
    expect(document.querySelector(".settings-nav__item.is-danger")).toBeNull();
    expect(
      project.getAllByRole("button").map((item) => item.textContent)
    ).toEqual(["Project", "Git", "Checks"]);
    // presets, the home chips and the defaults of new projects are gone
    for (const name of [
      "Presets",
      "Home",
      "New projects",
      "Models by kind",
      "Channels",
      "Memory sync",
      "Default models",
    ]) {
      expect(nav.querySelector(`button:nth-of-type(1)`)?.textContent).not.toBe(
        name
      );
      expect(within(nav).queryByRole("button", { name })).toBeNull();
    }
  });

  it("keeps one footer per saving section and none for providers and the server", () => {
    render(
      <SettingsView
        settings={SETTINGS}
        connections={CONNECTIONS}
        onSaved={vi.fn()}
        onClose={vi.fn()}
      />
    );
    expect(foot()).not.toBeNull();

    openSection("Providers");
    expect(foot()).toBeNull();

    openSection("System");
    expect(foot()).toBeNull();

    openSection("Agents");
    expect(within(foot()!).getByRole("button", { name: "Save" })).toBeTruthy();
    expect(
      within(foot()!).getByRole("button", { name: "Cancel" })
    ).toBeTruthy();
  });

  it("applies name, language and theme on Salva only", async () => {
    const onUserName = vi.fn();
    const onSetTheme = vi.fn();
    render(
      <SettingsView
        settings={SETTINGS}
        connections={CONNECTIONS}
        onSaved={vi.fn()}
        onClose={vi.fn()}
        userName="Ada"
        onUserName={onUserName}
        theme="light"
        onSetTheme={onSetTheme}
      />
    );
    const nameField = screen.getByLabelText("Your name");
    expect(nameField.hasAttribute("data-bwignore")).toBe(true);
    fireEvent.change(nameField, {
      target: { value: "Grace" },
    });
    pickOption("Language", "Italiano");
    fireEvent.click(screen.getByRole("radio", { name: "Dark" }));

    // nothing applies before Salva: the interface is still English, the theme still light
    expect(screen.getByText("Language")).toBeTruthy();
    expect(
      (screen.getByRole("radio", { name: "Dark" }) as HTMLInputElement).checked
    ).toBe(true);
    expect(onUserName).not.toHaveBeenCalled();
    expect(onSetTheme).not.toHaveBeenCalled();
    expect(saveAppSetting).not.toHaveBeenCalled();

    fireEvent.click(within(foot()!).getByRole("button", { name: "Save" }));

    await waitFor(() => expect(onUserName).toHaveBeenCalledWith("Grace"));
    // one save for the three, so the user memory gets one commit
    await waitFor(() =>
      expect(saveAppSetting).toHaveBeenCalledWith({
        user_name: "Grace",
        language: "it",
        theme: "dark",
      })
    );
    expect(saveAppSetting).toHaveBeenCalledTimes(1);
    expect(mockedPut).not.toHaveBeenCalled();
    expect(onSetTheme).toHaveBeenCalledWith("dark");
  });

  it("picks the theme from two preview cards, not a switch", () => {
    render(
      <SettingsView
        settings={SETTINGS}
        connections={CONNECTIONS}
        onSaved={vi.fn()}
        onClose={vi.fn()}
        theme="light"
      />
    );
    const light = screen.getByRole("radio", {
      name: "Light",
    }) as HTMLInputElement;
    const dark = screen.getByRole("radio", {
      name: "Dark",
    }) as HTMLInputElement;
    expect(light.checked).toBe(true);
    fireEvent.click(dark);
    expect(dark.checked).toBe(true);
    expect(screen.queryByRole("switch")).toBeNull();
  });

  it("discards the drafts of a section when the user switches to another one", () => {
    const onSetTheme = vi.fn();
    render(
      <SettingsView
        settings={SETTINGS}
        connections={CONNECTIONS}
        onSaved={vi.fn()}
        onClose={vi.fn()}
        userName="Ada"
        theme="light"
        onSetTheme={onSetTheme}
      />
    );
    fireEvent.change(screen.getByLabelText("Your name"), {
      target: { value: "Grace" },
    });
    pickOption("Language", "Italiano");
    fireEvent.click(screen.getByRole("radio", { name: "Dark" }));

    openSection("System");
    openSection("Profile");

    // back to the values the server holds: nothing survived the switch
    expect((screen.getByLabelText("Your name") as HTMLInputElement).value).toBe(
      "Ada"
    );
    expect(selectText("Language")).toBe("English");
    expect(
      (screen.getByRole("radio", { name: "Light" }) as HTMLInputElement).checked
    ).toBe(true);
    expect(onSetTheme).not.toHaveBeenCalled();
  });

  it("closes on Escape", () => {
    const onClose = vi.fn();
    render(
      <SettingsView
        settings={SETTINGS}
        connections={CONNECTIONS}
        onSaved={vi.fn()}
        onClose={onClose}
      />
    );
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalled();
  });
});

describe("SettingsView providers", () => {
  it("lists providers as rows with icons only and no page-level save", () => {
    render(
      <SettingsView
        settings={SETTINGS}
        connections={CONNECTIONS}
        onSaved={vi.fn()}
        onClose={vi.fn()}
      />
    );
    openSection("Providers");

    // one row per provider, no table
    expect(screen.queryByRole("table")).toBeNull();
    const list = within(screen.getByRole("list"));
    // the row keeps what a row needs, and nothing that moved into the edit modal
    expect(list.getByText("Claude Pro")).toBeTruthy();
    expect(list.getAllByText(/Claude Code · Subscription/)).toHaveLength(2);
    expect(list.queryByText("docs")).toBeNull();
    expect(list.queryByText("policy, not a sandbox")).toBeNull();
    // the red status dot explains itself in its tooltip
    expect(list.getByRole("img", { name: "no key" })).toBeTruthy();

    expect(
      screen.getByRole("button", { name: "Edit Claude Pro" })
    ).toBeTruthy();
    expect(screen.getByRole("button", { name: "Edit DeepSeek" })).toBeTruthy();
    // The Claude subscription can be removed too, and added back from the wizard
    expect(
      screen.getByRole("button", { name: "Remove Claude Pro" })
    ).toBeTruthy();
    expect(
      screen.getByRole("button", { name: "Remove DeepSeek" })
    ).toBeTruthy();
    // no text buttons for the row actions, and no Save: the page writes nothing
    expect(screen.queryByRole("button", { name: "Edit" })).toBeNull();
    expect(foot()).toBeNull();
  });

  it("edits a provider in its own modal: colour, models, information", async () => {
    vi.mocked(saveConnection).mockResolvedValue(CONNECTIONS[0]);
    mockedPut.mockResolvedValue({
      ...SETTINGS,
      appearance: { connection_colors: { "claude-pro": "#112233" } },
    });
    const onConnectionsChanged = vi.fn();
    const onSaved = vi.fn();
    render(
      <SettingsView
        settings={SETTINGS}
        connections={CONNECTIONS}
        onSaved={onSaved}
        onClose={vi.fn()}
        onConnectionsChanged={onConnectionsChanged}
      />
    );
    openSection("Providers");

    fireEvent.click(screen.getByRole("button", { name: "Edit Claude Pro" }));
    const dialog = await screen.findByRole("dialog", {
      name: "Edit Claude Pro",
    });
    const save = within(dialog).getByRole("button", {
      name: "Save",
    }) as HTMLButtonElement;
    // nothing changed: nothing to save
    expect(save.disabled).toBe(true);
    // the colour is one row: the picker and an editable hex field
    const hex = within(dialog).getByLabelText(
      "Badge color, hex"
    ) as HTMLInputElement;
    expect(hex.value).toBe("#d49a68");
    fireEvent.change(hex, { target: { value: "#11223" } });
    expect(save.disabled).toBe(true); // not a colour yet
    fireEvent.change(hex, { target: { value: "#112233" } });
    expect(save.disabled).toBe(false);

    // the models are checkboxes of the connection's own list, the enabled ones checked
    const sonnet = within(dialog).getByRole("checkbox", {
      name: "sonnet",
    }) as HTMLInputElement;
    expect(sonnet.checked).toBe(true);
    fireEvent.click(sonnet);
    fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));

    await waitFor(() =>
      expect(saveConnection).toHaveBeenCalledWith({
        id: "claude-pro",
        models: ["opus", "haiku"],
      })
    );
    await waitFor(() =>
      expect(mockedPut).toHaveBeenCalledWith({
        appearance: { connection_colors: { "claude-pro": "#112233" } },
      })
    );
    await waitFor(() => expect(onConnectionsChanged).toHaveBeenCalled());
    await waitFor(() =>
      expect(
        screen.queryByRole("dialog", { name: "Edit Claude Pro" })
      ).toBeNull()
    );
  });

  it("keeps Salva disabled while no model is checked", async () => {
    render(
      <SettingsView
        settings={SETTINGS}
        connections={CONNECTIONS}
        onSaved={vi.fn()}
        onClose={vi.fn()}
      />
    );
    openSection("Providers");
    fireEvent.click(screen.getByRole("button", { name: "Edit DeepSeek" }));
    const dialog = await screen.findByRole("dialog", { name: "Edit DeepSeek" });

    fireEvent.click(
      within(dialog).getByRole("checkbox", { name: "deepseek-v4-flash" })
    );
    expect(
      (
        within(dialog).getByRole("button", {
          name: "Save",
        }) as HTMLButtonElement
      ).disabled
    ).toBe(true);
    expect(within(dialog).getByText("Check at least one model.")).toBeTruthy();
  });

  it("asks before removing a provider", async () => {
    vi.mocked(removeConnection).mockResolvedValue({
      id: "deepseek",
      enabled: false,
    });
    const onConnectionsChanged = vi.fn();
    render(
      <SettingsView
        settings={SETTINGS}
        connections={CONNECTIONS}
        onSaved={vi.fn()}
        onClose={vi.fn()}
        onConnectionsChanged={onConnectionsChanged}
      />
    );
    openSection("Providers");
    fireEvent.click(screen.getByRole("button", { name: "Remove DeepSeek" }));

    const confirm = await screen.findByRole("alertdialog");
    expect(within(confirm).getByText(/Remove DeepSeek/)).toBeTruthy();
    expect(removeConnection).not.toHaveBeenCalled();
    fireEvent.click(within(confirm).getByRole("button", { name: "Remove" }));

    await waitFor(() =>
      expect(removeConnection).toHaveBeenCalledWith("deepseek")
    );
    await waitFor(() => expect(onConnectionsChanged).toHaveBeenCalled());
  });
  it("closes only the confirmation on Escape, never the Settings modal under it", async () => {
    const onClose = vi.fn();
    render(
      <SettingsView
        settings={SETTINGS}
        connections={CONNECTIONS}
        onSaved={vi.fn()}
        onClose={onClose}
      />
    );
    openSection("Providers");
    fireEvent.click(screen.getByRole("button", { name: "Remove DeepSeek" }));
    expect(await screen.findByRole("alertdialog")).toBeTruthy();

    fireEvent.keyDown(document, { key: "Escape" });

    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(screen.getByRole("dialog", { name: "Settings" })).toBeTruthy();
    expect(onClose).not.toHaveBeenCalled();
  });
});

describe("SettingsView agents", () => {
  it("shows the loop limit the server holds when Agents is the first section opened", async () => {
    vi.mocked(getProjectSettings).mockResolvedValue({
      git: {},
      checks: [],
      channels: { loop_limit: 7 },
    });
    render(
      <SettingsView
        settings={SETTINGS}
        connections={CONNECTIONS}
        onSaved={vi.fn()}
        onClose={vi.fn()}
      />
    );

    openSection("Agents");

    await waitFor(() =>
      expect(
        (screen.getByLabelText("Loop limit") as HTMLInputElement).value
      ).toBe("7")
    );
  });

  it("changes the loop limit with the minus and plus buttons", async () => {
    vi.mocked(getProjectSettings).mockResolvedValue({
      git: {},
      checks: [],
      channels: { loop_limit: 20 },
    });
    render(
      <SettingsView
        settings={SETTINGS}
        connections={CONNECTIONS}
        onSaved={vi.fn()}
        onClose={vi.fn()}
      />
    );
    openSection("Agents");
    await waitFor(() =>
      expect(
        (screen.getByLabelText("Loop limit") as HTMLInputElement).value
      ).toBe("20")
    );
    fireEvent.click(screen.getByRole("button", { name: "More" }));
    fireEvent.click(screen.getByRole("button", { name: "More" }));
    fireEvent.click(screen.getByRole("button", { name: "Fewer" }));
    expect(
      (screen.getByLabelText("Loop limit") as HTMLInputElement).value
    ).toBe("21");
    expect(
      (
        within(foot()!).getByRole("button", {
          name: "Save",
        }) as HTMLButtonElement
      ).disabled
    ).toBe(false);
  });

  it("saves the global loop limit from the footer", async () => {
    vi.mocked(getProjectSettings).mockResolvedValue({
      git: {},
      checks: [],
      channels: { loop_limit: 20 },
    });
    mockedProject.mockResolvedValue({
      git: {},
      checks: [],
      channels: { loop_limit: 30 },
    });
    render(
      <SettingsView
        settings={SETTINGS}
        connections={CONNECTIONS}
        onSaved={vi.fn()}
        onClose={vi.fn()}
      />
    );

    openSection("Agents");
    fireEvent.change(screen.getByLabelText("Loop limit"), {
      target: { value: "30" },
    });
    fireEvent.click(within(foot()!).getByRole("button", { name: "Save" }));

    await waitFor(() =>
      expect(mockedProject).toHaveBeenCalledWith({
        channels: { loop_limit: 30 },
      })
    );
  });
});

/** The app settings with the memory's own remote set: the case where "Advanced" exists. */
const WITH_REMOTE: AppSettingsData = {
  language: "en",
  user_name: "Ada",
  memory: { remote: "git@x:m.git", push: "manual" },
  defaults_git: {},
};

describe("SettingsView user memory", () => {
  function openMemory(userName = "Ada") {
    render(
      <SettingsView
        settings={SETTINGS}
        connections={CONNECTIONS}
        onSaved={vi.fn()}
        onClose={vi.fn()}
        userName={userName}
      />
    );
    openSection("Memory");
  }

  it("shows one address, the backup repository, and no Advanced when memory.remote is empty", async () => {
    openMemory();
    expect(await screen.findByLabelText("Backup repository")).toBeTruthy();
    expect(screen.queryByText(/Advanced/)).toBeNull();
    expect(screen.queryByLabelText("Remote")).toBeNull();
  });

  it("keeps the old remote and its Push in a closed Advanced disclosure when memory.remote is set", async () => {
    vi.mocked(fetchAppSettings).mockResolvedValue(WITH_REMOTE);
    vi.mocked(fetchSync).mockResolvedValue({
      user: { repo: true, remote: "git@x:m.git", unpushed: 0 },
      push: "manual",
      backup: "",
      projects: {},
    });
    openMemory();
    const summary = await screen.findByText(
      "Advanced: separate remote of your memory"
    );
    const details = summary.closest("details")!;
    expect(details.open).toBe(false);
    expect(within(details).getByLabelText("Remote")).toBeTruthy();
    expect(within(details).getByText(/shared by every project/)).toBeTruthy();
    expect(within(details).getByRole("button", { name: "Push" })).toBeTruthy();
  });

  it("shows the commits to send when the fetch says how far the remote is", async () => {
    vi.mocked(fetchAppSettings).mockResolvedValue(WITH_REMOTE);
    vi.mocked(fetchSync).mockResolvedValue({
      user: { repo: true, remote: "git@x:m.git", unpushed: 2 },
      push: "manual",
      backup: "",
      projects: {},
    });
    vi.mocked(fetchRemote).mockResolvedValue({
      ok: true,
      error: null,
      ahead: 2,
      behind: 1,
    });
    openMemory();

    expect(
      await screen.findByText("2 commits to send · 1 commits behind")
    ).toBeTruthy();
    const push = screen.getByRole("button", {
      name: "Push",
    }) as HTMLButtonElement;
    expect(push.disabled).toBe(false);
  });

  it("falls back to the local count when the fetch fails", async () => {
    vi.mocked(fetchAppSettings).mockResolvedValue(WITH_REMOTE);
    vi.mocked(fetchSync).mockResolvedValue({
      user: { repo: true, remote: "git@x:m.git", unpushed: 3 },
      push: "manual",
      backup: "",
      projects: {},
    });
    vi.mocked(fetchRemote).mockResolvedValue({
      ok: false,
      error: "Host key verification failed",
      ahead: null,
      behind: null,
    });
    openMemory();

    expect(
      await screen.findByText(
        "Host key verification failed · 3 commits to send"
      )
    ).toBeTruthy();
  });

  it("saves the remote from the footer and pushes from Advanced", async () => {
    vi.mocked(fetchAppSettings).mockResolvedValue(WITH_REMOTE);
    vi.mocked(fetchSync).mockResolvedValue({
      user: { repo: true, remote: "git@x:m.git", unpushed: 2 },
      push: "manual",
      backup: "",
      projects: {},
    });
    vi.mocked(fetchRemote).mockResolvedValue({
      ok: true,
      error: null,
      ahead: 2,
      behind: 0,
    });
    mockedApp.mockResolvedValue(WITH_REMOTE);
    vi.mocked(pushStore).mockResolvedValue({ ok: true, unpushed: 0 });
    openMemory();

    const remote = await screen.findByLabelText("Remote");
    expect(remote.hasAttribute("data-bwignore")).toBe(true);
    fireEvent.change(remote, { target: { value: "git@x:n.git" } });
    fireEvent.click(within(foot()!).getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(mockedApp).toHaveBeenCalledWith({
        memory: { remote: "git@x:n.git" },
      })
    );
    expect(mockedPut).not.toHaveBeenCalled();

    await waitFor(() =>
      expect(
        (screen.getByRole("button", { name: "Push" }) as HTMLButtonElement)
          .disabled
      ).toBe(false)
    );
    fireEvent.click(screen.getByRole("button", { name: "Push" }));
    await waitFor(() => expect(pushStore).toHaveBeenCalledWith("user"));
  });

  it("with no backup yet, asks for the address and saves and backs up in one go", async () => {
    mockedApp.mockResolvedValue({
      ...WITH_REMOTE,
      memory: { remote: "", push: "manual", backup: "git@x:b.git" },
    });
    vi.mocked(pushBackup).mockResolvedValue([
      { branch: "user", name: "", ok: true, error: null },
    ]);
    openMemory();

    expect(
      await screen.findByText(
        "No backup: the memories exist only on this machine."
      )
    ).toBeTruthy();
    const save = within(foot()!).getByRole("button", {
      name: "Save",
    }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Backup repository"), {
      target: { value: "git@x:b.git" },
    });
    fireEvent.click(
      within(foot()!).getByRole("button", { name: "Save and back up" })
    );
    await waitFor(() =>
      expect(mockedApp).toHaveBeenCalledWith({
        memory: { remote: "", backup: "git@x:b.git" },
      })
    );
    await waitFor(() => expect(pushBackup).toHaveBeenCalled());
  });

  it("does not save an address the server cannot reach, and says why", async () => {
    vi.mocked(checkBackup).mockResolvedValue({ ok: false, reason: "auth" });
    openMemory();
    await screen.findByText(
      "No backup: the memories exist only on this machine."
    );
    fireEvent.change(screen.getByLabelText("Backup repository"), {
      target: { value: "https://github.com/me/mem.git" },
    });
    fireEvent.click(
      within(foot()!).getByRole("button", { name: "Save and back up" })
    );
    expect(
      await screen.findByText(/The repository refused the login/)
    ).toBeTruthy();
    expect(checkBackup).toHaveBeenCalledWith("https://github.com/me/mem.git");
    expect(mockedApp).not.toHaveBeenCalled();
    // editing the address clears the verdict
    fireEvent.change(screen.getByLabelText("Backup repository"), {
      target: { value: "https://github.com/me/mem2.git" },
    });
    expect(screen.queryByText(/The repository refused the login/)).toBeNull();
  });

  it("shows a set backup address locked, and the pencil unlocks it", async () => {
    vi.mocked(fetchBackup).mockResolvedValue({
      backup: "git@x:b.git",
      backup_dir: "",
      export_name: "a.bundle",
      stores: [],
      restorable: [],
      registered: [],
    });
    mockedApp.mockResolvedValue({
      ...WITH_REMOTE,
      memory: { remote: "", push: "manual", backup: "git@x:b.git" },
    });
    openMemory();
    const field = () =>
      screen.getByLabelText("Backup repository") as HTMLInputElement;
    await screen.findByRole("button", { name: "Change" });
    expect(field().value).toBe("git@x:b.git");
    expect(field().readOnly).toBe(true);
    expect(field().tabIndex).toBe(-1);
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    expect(field().readOnly).toBe(false);
    expect(screen.queryByRole("button", { name: "Change" })).toBeNull();
  });

  it("shows the status line, the memories with their last backup, and the file name preview", async () => {
    vi.mocked(fetchBackup).mockResolvedValue({
      backup: "git@x:b.git",
      backup_dir: "",
      export_name: "Ada_Lee_chassis_mem_20261119-0933.bundle",
      stores: [
        {
          branch: "user",
          name: "",
          unpushed: 0,
          last_push: new Date().toISOString(),
        },
        { branch: "project/a", name: "Shop", unpushed: 2, last_push: null },
      ],
      restorable: [],
      registered: [],
    });
    openMemory("Ada Lee");
    expect(await screen.findByText("Shop")).toBeTruthy();
    expect(
      screen.getByText("2 changes to save", {
        selector: ".memory-backup__when",
      })
    ).toBeTruthy();
    expect(
      screen.getByText("Ada_Lee_chassis_mem_20261119-0933.bundle")
    ).toBeTruthy();
    expect(screen.getByRole("button", { name: "Export…" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Back up now" })).toBeTruthy();
  });

  it("shows a spinner while backing up and a green check per memory when it is done", async () => {
    vi.mocked(fetchBackup).mockResolvedValue({
      backup: "git@x:b.git",
      backup_dir: "",
      export_name: "x.bundle",
      stores: [{ branch: "user", name: "", unpushed: 1, last_push: null }],
      restorable: [],
      registered: [],
    });
    let finish: (
      rows: Awaited<ReturnType<typeof pushBackup>>
    ) => void = () => {};
    vi.mocked(pushBackup).mockReturnValue(
      new Promise((resolve) => (finish = resolve))
    );
    openMemory();
    fireEvent.click(await screen.findByRole("button", { name: "Back up now" }));
    expect((await screen.findAllByRole("progressbar")).length).toBeGreaterThan(
      0
    );
    finish([{ branch: "user", name: "", ok: true, error: null }]);
    expect(await screen.findByLabelText("Backed up")).toBeTruthy();
    expect(screen.queryByRole("progressbar")).toBeNull();
  });

  it("shows a spinner while the backup file is built, then a check with its name", async () => {
    let finish: (file: { blob: Blob; name: string }) => void = () => {};
    vi.mocked(downloadBackup).mockReturnValue(
      new Promise((resolve) => (finish = resolve))
    );
    const created = vi.fn().mockReturnValue("blob:x");
    vi.stubGlobal("URL", {
      createObjectURL: created,
      revokeObjectURL: vi.fn(),
    });
    openMemory();
    fireEvent.click(await screen.findByRole("button", { name: "Export…" }));
    expect(await screen.findByRole("progressbar")).toBeTruthy();
    expect(
      (screen.getByRole("button", { name: "Exporting…" }) as HTMLButtonElement)
        .disabled
    ).toBe(true);
    finish({ blob: new Blob(["x"]), name: "Ada_chassis_mem.bundle" });
    expect(
      await screen.findByText(/Backup file ready: Ada_chassis_mem.bundle/)
    ).toBeTruthy();
    expect(created).toHaveBeenCalled();
    expect(screen.queryByRole("progressbar")).toBeNull();
    vi.unstubAllGlobals();
  });

  it("says why the backup file could not be made", async () => {
    vi.mocked(downloadBackup).mockRejectedValue(
      new Error("the user memory is missing")
    );
    openMemory();
    fireEvent.click(await screen.findByRole("button", { name: "Export…" }));
    expect(await screen.findByText("the user memory is missing")).toBeTruthy();
  });

  it("shows the connection and model the extraction really uses, with no Automatic option", async () => {
    vi.mocked(fetchAppSettings).mockResolvedValue({
      language: "en",
      user_name: "Ada",
      memory: { remote: "", push: "manual" },
      extraction: {
        enabled: true,
        connection: "",
        model: "",
        idle_minutes: 10,
        min_turns: 2,
        stop_min_turns: 3,
        resolved: { connection: "claude-pro", model: "haiku", effort: "low" },
      },
      defaults_git: {},
    });
    openMemory();
    await waitFor(() =>
      expect(selectText("Extraction connection")).toBe("Claude Pro")
    );
    // the effort sits in the model's own line: shown, never chosen
    expect(selectText("Extraction model")).toBe("haiku · Effort: Low");
    expect(
      (
        screen.getByRole("switch", { name: "Active" }) as HTMLButtonElement
      ).getAttribute("aria-checked")
    ).toBe("true");
    fireEvent.click(selectTrigger("Extraction connection"));
    const listed = within(
      screen.getByRole("listbox", { name: "Extraction connection" })
    ).getAllByRole("option");
    // only the connections a session can start on, and no "Automatic"
    expect(listed.map((item) => item.textContent)).toEqual(["Claude Pro"]);
  });

  it("saves a connection and model picked from the catalog; the effort is text, not a picker", async () => {
    vi.mocked(fetchAppSettings).mockResolvedValue({
      language: "en",
      user_name: "Ada",
      memory: { remote: "", push: "manual" },
      extraction: {
        enabled: true,
        connection: "",
        model: "",
        idle_minutes: 10,
        min_turns: 2,
        stop_min_turns: 3,
        resolved: { connection: "claude-pro", model: "haiku", effort: null },
      },
      defaults_git: {},
    });
    openMemory();
    await waitFor(() => expect(selectText("Extraction model")).toBe("haiku"));
    expect(screen.queryByText(/effort:/)).toBeNull(); // a model without effort shows nothing
    expect(screen.queryByLabelText(/effort/i)).toBeNull();
    pickOption("Extraction model", "sonnet");
    fireEvent.click(within(foot()!).getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(mockedApp).toHaveBeenCalledWith({
        memory: { remote: "", extraction_model: "sonnet" },
      })
    );
  });

  it("switches the automatic notes off as a draft that Save applies", async () => {
    openMemory();
    const toggle = await screen.findByRole("switch", { name: "Active" });
    fireEvent.click(toggle);
    expect(toggle.getAttribute("aria-checked")).toBe("false");
    expect(mockedApp).not.toHaveBeenCalled();
    fireEvent.click(within(foot()!).getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(mockedApp).toHaveBeenCalledWith({
        memory: { remote: "", extraction: "off" },
      })
    );
  });
});

describe("SettingsView project, git and checks", () => {
  it("saves the project badge colour from the footer", async () => {
    mockedPut.mockResolvedValueOnce(SETTINGS);
    render(
      <SettingsView
        settings={SETTINGS}
        connections={CONNECTIONS}
        onSaved={vi.fn()}
        onClose={vi.fn()}
      />
    );
    openSection("Project");
    fireEvent.change(await screen.findByLabelText("Project badge color"), {
      target: { value: "#aa00ff" },
    });
    fireEvent.click(within(foot()!).getByRole("button", { name: "Save" }));

    await waitFor(() => expect(mockedPut).toHaveBeenCalled());
    expect(mockedPut.mock.calls[0][0].appearance?.project_color).toBe(
      "#aa00ff"
    );
  });

  it("asks the shell to re-read the projects at once after the colour is saved", async () => {
    mockedPut.mockResolvedValueOnce(SETTINGS);
    const onAppearanceSaved = vi.fn();
    render(
      <SettingsView
        settings={SETTINGS}
        connections={CONNECTIONS}
        onSaved={vi.fn()}
        onAppearanceSaved={onAppearanceSaved}
        onClose={vi.fn()}
      />
    );
    openSection("Project");
    fireEvent.change(await screen.findByLabelText("Project badge color"), {
      target: { value: "#00ff88" },
    });
    fireEvent.click(within(foot()!).getByRole("button", { name: "Save" }));

    // the tab strip and the project list read the colour from GET /api/projects
    await waitFor(() => expect(onAppearanceSaved).toHaveBeenCalledTimes(1));
  });

  it("writes the project git conventions and checks, leaving unset what is unset", async () => {
    vi.mocked(getProjectSettings).mockResolvedValue({
      git: { merge: "no-ff" },
      checks: [{ repo: "be", cmd: "make" }],
    });
    mockedProject.mockImplementation(async (value) => ({
      git: value.git ?? {},
      checks: value.checks ?? [],
      channels: { loop_limit: 20 },
    }));
    render(
      <SettingsView
        settings={SETTINGS}
        connections={CONNECTIONS}
        onSaved={vi.fn()}
        onClose={vi.fn()}
      />
    );
    openSection("Git");

    await waitFor(() =>
      expect(selectText("Merge")).toBe("Keep the branch in the history · no-ff")
    );
    // nothing to save until something changes
    expect(
      (
        within(foot()!).getByRole("button", {
          name: "Save",
        }) as HTMLButtonElement
      ).disabled
    ).toBe(true);
    pickOption("Branch names", "feat/{slug}");
    pickOption("Push", "Not set");
    fireEvent.click(within(foot()!).getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(mockedProject).toHaveBeenCalledWith({
        git: { merge: "no-ff", branch_pattern: "feat/{slug}" },
        checks: [{ repo: "be", cmd: "make" }],
      })
    );
  });
});

describe("SettingsView server", () => {
  beforeEach(() => {
    vi.mocked(fetchWorkingSessions).mockResolvedValue({ sessions: [] });
  });

  it("stops the server only after confirmation", async () => {
    vi.mocked(shutdownServer).mockResolvedValueOnce({ status: "stopping" });
    render(
      <SettingsView
        settings={SETTINGS}
        connections={CONNECTIONS}
        onSaved={vi.fn()}
        onClose={vi.fn()}
      />
    );

    openSection("System");
    fireEvent.click(screen.getByRole("button", { name: "Stop…" }));
    const dialog = await screen.findByRole("alertdialog");
    expect(dialog.textContent).toContain(
      "Open sessions are saved to memory before closing."
    );
    expect(shutdownServer).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Shut down" }));

    await waitFor(() => expect(shutdownServer).toHaveBeenCalledTimes(1));
    expect(await screen.findByText(/Server stopped/)).toBeTruthy();
  });

  it("names the working sessions in the confirmation, and Cancel stops nothing", async () => {
    vi.mocked(fetchWorkingSessions).mockResolvedValue({
      sessions: [{ id: "S-1", title: "Fix it", project: "alpha" }],
    });
    render(
      <SettingsView
        settings={SETTINGS}
        connections={CONNECTIONS}
        onSaved={vi.fn()}
        onClose={vi.fn()}
      />
    );

    openSection("System");
    fireEvent.click(screen.getByRole("button", { name: "Stop…" }));
    const dialog = await screen.findByRole("alertdialog");
    expect(screen.getByRole("listitem").textContent).toBe("Fix it");
    expect(dialog.textContent).toContain("close the working sessions forcibly");
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(shutdownServer).not.toHaveBeenCalled();
  });

  it("reports a failed shutdown", async () => {
    vi.mocked(shutdownServer).mockRejectedValueOnce(new Error("nope"));
    render(
      <SettingsView
        settings={SETTINGS}
        connections={CONNECTIONS}
        onSaved={vi.fn()}
        onClose={vi.fn()}
      />
    );

    openSection("System");
    fireEvent.click(screen.getByRole("button", { name: "Stop…" }));
    fireEvent.click(await screen.findByRole("button", { name: "Shut down" }));
    expect(await screen.findByText("Could not stop the server")).toBeTruthy();
  });
});

describe("SettingsView with an ACP provider", () => {
  it("names the harness and keeps the permission note in the edit modal", async () => {
    render(
      <SettingsView
        settings={SETTINGS}
        connections={[...CONNECTIONS, ACP_CONNECTION]}
        onSaved={vi.fn()}
        onClose={vi.fn()}
      />
    );
    openSection("Providers");
    // the row names the connection and, under it, what runs it
    expect(screen.getByText("OpenCode")).toBeTruthy();
    expect(screen.getByText(/OpenCode · Subscription · Ready/)).toBeTruthy();
    // the note is in the edit modal, with the docs link
    fireEvent.click(screen.getByRole("button", { name: "Edit OpenCode" }));
    const dialog = await screen.findByRole("dialog", { name: "Edit OpenCode" });
    expect(
      within(dialog).getByText(/chassis holds it back with approval requests/)
    ).toBeTruthy();
    expect(
      within(dialog).getByRole("link", { name: "Documentation" })
    ).toBeTruthy();
    expect(listHarnesses).toBeTruthy();
  });
});

describe("SettingsView, the key of an API-key provider", () => {
  it("shows where the key lives and never its value", async () => {
    render(
      <SettingsView
        settings={SETTINGS}
        connections={[...CONNECTIONS, KEYED_CONNECTION, COMMAND_CONNECTION]}
        onSaved={vi.fn()}
        onClose={vi.fn()}
      />
    );
    openSection("Providers");

    fireEvent.click(screen.getByRole("button", { name: "Edit DeepSeek key" }));
    const dialog = await screen.findByRole("dialog", {
      name: "Edit DeepSeek key",
    });
    expect(within(dialog).getByText("Keyring")).toBeTruthy();
    expect(
      within(dialog).getByRole("button", { name: "Replace the key" })
    ).toBeTruthy();
    // the two sources are only offered once "Replace the key" is pressed
    expect(
      within(dialog).queryByRole("group", { name: "Where the key lives" })
    ).toBeNull();
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));

    fireEvent.click(screen.getByRole("button", { name: "Edit Gateway" }));
    const envDialog = await screen.findByRole("dialog", {
      name: "Edit Gateway",
    });
    // The command itself, and the live answer of the probe (never a value)
    expect(within(envDialog).getByText("printenv GATEWAY_KEY")).toBeTruthy();
    await waitFor(() =>
      expect(connectionSecretStatus).toHaveBeenCalledWith("ds-cmd")
    );
    fireEvent.click(within(envDialog).getByRole("button", { name: "Cancel" }));
  });

  it("replaces the key from the edit modal", async () => {
    vi.mocked(saveConnection).mockResolvedValue(KEYED_CONNECTION);
    render(
      <SettingsView
        settings={SETTINGS}
        connections={[KEYED_CONNECTION]}
        onSaved={vi.fn()}
        onClose={vi.fn()}
        onConnectionsChanged={vi.fn()}
      />
    );
    openSection("Providers");
    fireEvent.click(screen.getByRole("button", { name: "Edit DeepSeek key" }));
    const dialog = await screen.findByRole("dialog", {
      name: "Edit DeepSeek key",
    });

    fireEvent.click(
      within(dialog).getByRole("button", { name: "Replace the key" })
    );
    const field = await within(dialog).findByLabelText("API key");
    fireEvent.change(field, { target: { value: "sk-new-value" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));

    await waitFor(() =>
      expect(setConnectionSecret).toHaveBeenCalledWith("ds-key", {
        secret: { keyring: "ds-key" },
        key: "sk-new-value",
      })
    );
  });

  it("says the key is deleted when an API-key provider is removed", async () => {
    render(
      <SettingsView
        settings={SETTINGS}
        connections={[KEYED_CONNECTION]}
        onSaved={vi.fn()}
        onClose={vi.fn()}
      />
    );
    openSection("Providers");
    fireEvent.click(
      screen.getByRole("button", { name: "Remove DeepSeek key" })
    );
    const confirm = await screen.findByRole("alertdialog");
    expect(
      within(confirm).getByText(/deleted from the system keyring/)
    ).toBeTruthy();
  });
});
