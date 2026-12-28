// @vitest-environment jsdom
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  checkConnection,
  endpointModels,
  fetchPresets,
  keyringStatus,
  listHarnesses,
  saveConnection,
  testEndpoint,
} from "@/api/SessionsApi";
import type {
  ProviderPreset,
  HarnessInfo,
} from "@/globals/ts/types/DataInterfaces";
import type {
  ConnectionCheck,
  ConnectionInfo,
} from "@/globals/ts/types/ResInterfaces";
import AddProviderModal from "./AddProviderModal";

vi.mock("@/api/SessionsApi", () => ({
  fetchPresets: vi.fn(),
  listHarnesses: vi.fn(),
  keyringStatus: vi.fn(),
  checkConnection: vi.fn(),
  endpointModels: vi.fn(),
  testEndpoint: vi.fn(),
  saveConnection: vi.fn(),
}));

const CLAUDE: HarnessInfo = {
  id: "claude-code",
  label: "Claude Code",
  installed: true,
  missing: [],
  verified: true,
  docs: "https://example.test/claude",
  via: "npx",
  supports_endpoint: true,
  login_hint: "claude",
  configured: [],
};

const OPENCODE: HarnessInfo = {
  id: "opencode",
  label: "OpenCode",
  installed: true,
  missing: [],
  verified: true,
  docs: "https://opencode.ai/docs/acp/",
  via: "binary",
  supports_endpoint: false,
  login_hint: "opencode auth login",
  configured: [],
};

/** Not in the list: only the verified harnesses are offered. */
const GEMINI: HarnessInfo = {
  ...OPENCODE,
  id: "gemini",
  label: "Gemini CLI",
  verified: false,
};

const OK_CHECK: ConnectionCheck = {
  id: "opencode",
  ok: true,
  error: null,
  label: "OpenCode",
  harness: "opencode",
  models: ["opencode-go/deepseek-v4.1-flash", "opencode-go/kimi-k3"],
  installed: true,
  verified: true,
  docs_url: "https://opencode.ai/docs/acp/",
  via: "binary",
};

const SAVED: ConnectionInfo = {
  id: "opencode",
  label: "OpenCode",
  harness: "opencode",
  harness_label: "OpenCode",
  models: ["opencode-go/deepseek-v4.1-flash"],
  available: true,
  reason: null,
  efforts: {},
};

function open() {
  const onSaved = vi.fn();
  const onCancel = vi.fn();
  render(<AddProviderModal onCancel={onCancel} onSaved={onSaved} />);
  return { onSaved, onCancel };
}

/** Step 1 is a list of cards: click the one that matches. */
async function chooseType(name: RegExp | string) {
  fireEvent.click(await screen.findByRole("button", { name }));
}

/** The card whose name is exactly *name* (the accessible name also carries its text). */
async function card(name: string): Promise<HTMLButtonElement> {
  const list = await screen.findByRole("list", { name: "Harness" });
  const found = within(list)
    .getAllByRole("button")
    .find((item) => item.querySelector(".ptype__name")?.textContent === name);
  if (!found) {
    throw new Error(`no card named ${name}`);
  }
  return found as HTMLButtonElement;
}

const PRESETS: ProviderPreset[] = [
  {
    id: "deepseek",
    label: "DeepSeek",
    env: "DEEPSEEK_API_KEY",
    env_found: false,
    docs: "https://api-docs.deepseek.com/",
    endpoints: [
      {
        id: "anthropic",
        label: "Anthropic API",
        url: "https://api.deepseek.com/anthropic",
      },
    ],
  },
  {
    id: "mimo",
    label: "MiMo",
    env: "MIMO_API_KEY",
    env_found: false,
    docs: "https://platform.xiaomimimo.com/",
    endpoints: [
      {
        id: "token-plan-cn",
        label: "Token Plan CN",
        url: "https://token-plan-cn.example/anthropic",
      },
      {
        id: "token-plan-sgp",
        label: "Token Plan SGP",
        url: "https://token-plan-sgp.example/anthropic",
      },
      {
        id: "token-plan-ams",
        label: "Token Plan AMS",
        url: "https://token-plan-ams.example/anthropic",
      },
      {
        id: "payg",
        label: "Pay as you go",
        url: "https://api.example/anthropic",
      },
    ],
  },
];

beforeEach(() => {
  vi.mocked(listHarnesses).mockResolvedValue([OPENCODE, CLAUDE, GEMINI]);
  vi.mocked(fetchPresets).mockResolvedValue(PRESETS);
  vi.mocked(keyringStatus).mockResolvedValue({
    available: true,
    kind: null,
    reason: null,
  });
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("AddProviderModal step 1", () => {
  it("shows a searching line while the harness list is read, and no card", () => {
    vi.mocked(listHarnesses).mockReturnValue(
      new Promise<HarnessInfo[]>(() => {})
    );
    open();

    expect(screen.getByText("Looking for installed agents…")).toBeTruthy();
    expect(
      screen.getByRole("progressbar", { name: "Looking for installed agents…" })
    ).toBeTruthy();
    const list = screen.getByRole("list", { name: "Harness" });
    expect(list.getAttribute("aria-busy")).toBe("true");
    // A ul may only hold list items
    expect(list.querySelector(".ptype__searching")?.tagName).toBe("LI");
    expect(within(list).queryAllByRole("button")).toEqual([]);
    expect(screen.queryByText("…")).toBeNull();
  });

  it("puts the available agents first, a line, then the configured ones", async () => {
    vi.mocked(listHarnesses).mockResolvedValue([
      { ...CLAUDE, supports_endpoint: false, configured: ["claude-pro"] },
      OPENCODE,
      { ...OPENCODE, id: "codex", label: "Codex" },
    ]);
    open();
    const list = await screen.findByRole("list", { name: "Harness" });

    const buttons = within(list).getAllByRole("button");
    expect(
      buttons.map((item) => item.querySelector(".ptype__name")?.textContent)
    ).toEqual(["OpenCode", "Codex", "Claude Code"]);
    expect((buttons[2] as HTMLButtonElement).disabled).toBe(true);
    expect(list.querySelectorAll(".ptype__divider")).toHaveLength(1);
    // the divider sits between the two groups
    const items = Array.from(list.children) as HTMLElement[];
    expect(
      items.map((item) => item.classList.contains("ptype__divider"))
    ).toEqual([false, false, true, false]);
  });

  it("draws no line when nothing is configured", async () => {
    open();
    await screen.findByRole("list", { name: "Harness" });

    expect(document.querySelector(".ptype__divider")).toBeNull();
  });

  it("lists the verified harnesses, with another server for the one that takes it", async () => {
    open();
    const list = await screen.findByRole("list", { name: "Harness" });
    const names = within(list)
      .getAllByRole("button")
      .map((card) => card.querySelector(".ptype__name")?.textContent);
    expect(names).toEqual([
      "OpenCode",
      "Claude Code",
      "Claude Code — with an API key on another server",
    ]);
  });

  it("puts the installed harnesses first", async () => {
    vi.mocked(listHarnesses).mockResolvedValue([
      { ...OPENCODE, installed: false, missing: ["opencode"] },
      CLAUDE,
    ]);
    open();
    const list = await screen.findByRole("list", { name: "Harness" });
    const names = within(list)
      .getAllByRole("button")
      .map((card) => card.querySelector(".ptype__name")?.textContent);
    expect(names).toEqual([
      "Claude Code",
      "Claude Code — with an API key on another server",
      "OpenCode",
    ]);
  });

  it("keeps a configured harness listed, disabled", async () => {
    vi.mocked(listHarnesses).mockResolvedValue([
      { ...CLAUDE, configured: ["claude-pro"] },
      OPENCODE,
    ]);
    open();
    const claude = await card("Claude Code");
    expect(claude.disabled).toBe(true);
    expect(claude.textContent).toContain("Already configured");
  });

  it("disables a harness that is not installed, naming what is missing", async () => {
    vi.mocked(listHarnesses).mockResolvedValue([
      { ...CLAUDE, installed: false, missing: ["claude", "npx"] },
      OPENCODE,
    ]);
    open();
    const claude = await card("Claude Code");
    expect(claude.disabled).toBe(true);
    expect(claude.textContent).toContain("Not installed — missing claude, npx");
    const other = await card("Claude Code — with an API key on another server");
    expect(other.disabled).toBe(true);
  });
});

describe("AddProviderModal, a harness on its own sign-in", () => {
  it("checks it, shows its model names and saves the checked ones", async () => {
    vi.mocked(checkConnection).mockResolvedValue({
      ...OK_CHECK,
      id: "claude-code",
      label: "Claude Code",
      harness: "claude-code",
      models: ["claude-opus-5-5", "opus"],
      model_labels: { "claude-opus-5-5": "Opus 5.5" },
    });
    vi.mocked(saveConnection).mockResolvedValue({
      ...SAVED,
      id: "claude-code",
    });
    const { onSaved } = open();

    fireEvent.click(await card("Claude Code"));
    expect(checkConnection).toHaveBeenCalledWith("claude-code");
    // its own models, all unchecked, nothing to save yet
    const opus = (await screen.findByRole("checkbox", {
      name: "Opus 5.5",
    })) as HTMLInputElement;
    expect(opus.checked).toBe(false);
    expect(
      (screen.getByRole("button", { name: "Save" }) as HTMLButtonElement)
        .disabled
    ).toBe(true);
    fireEvent.click(opus);
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(saveConnection).toHaveBeenCalledWith({
        id: "claude-code",
        harness: "claude-code",
        label: "Claude Code",
        models: ["claude-opus-5-5"],
      })
    );
    expect(onSaved).toHaveBeenCalled();
  });
});

describe("AddProviderModal, a harness that lists its own models", () => {
  it("shows a spinner while it checks the agent", async () => {
    vi.mocked(checkConnection).mockReturnValue(new Promise(() => {}));
    open();
    await chooseType(/OpenCode/);
    expect(screen.getByRole("progressbar", { name: /Checking/ })).toBeTruthy();
    expect(document.querySelector(".empty--loading")).not.toBeNull();
  });

  it("checks the agent, then saves the checked models", async () => {
    vi.mocked(checkConnection).mockResolvedValue(OK_CHECK);
    vi.mocked(saveConnection).mockResolvedValue(SAVED);
    const { onSaved } = open();

    await chooseType(/OpenCode/);
    expect(checkConnection).toHaveBeenCalledWith("opencode");

    // all unchecked, and nothing to save yet (8b)
    // the name is the model's, without the `provider/` prefix; the saved value keeps the full id
    const flash = (await screen.findByRole("checkbox", {
      name: "deepseek-v4.1-flash",
    })) as HTMLInputElement;
    expect(flash.checked).toBe(false);
    expect(
      (screen.getByRole("button", { name: "Save" }) as HTMLButtonElement)
        .disabled
    ).toBe(true);

    fireEvent.click(flash);
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(saveConnection).toHaveBeenCalledWith({
        id: "opencode",
        harness: "opencode",
        label: "OpenCode",
        models: ["opencode-go/deepseek-v4.1-flash"],
      })
    );
    expect(onSaved).toHaveBeenCalledWith(SAVED);
  });

  it("shows one sentence and the details behind a toggle when the check fails", async () => {
    vi.mocked(checkConnection).mockResolvedValue({
      ...OK_CHECK,
      ok: false,
      error: "OpenCode does not answer",
      details: "`opencode models` returned nothing.",
      models: [],
    });
    open();

    await chooseType(/OpenCode/);
    expect(await screen.findByText("OpenCode does not answer")).toBeTruthy();
    expect(screen.queryByText(/returned nothing/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Details" }));
    expect(screen.getByText(/returned nothing/)).toBeTruthy();
  });
});

/** Step 2 of the API-key path is a preset . */
async function choosePreset(name: RegExp | string) {
  fireEvent.click(
    screen.getByRole("button", { name: "Choose the provider of the API" })
  );
  fireEvent.click(await screen.findByRole("option", { name }));
}

async function openApiKeyForm() {
  open();
  await chooseType(/Claude Code — with an API key on another server/);
}

describe("AddProviderModal, the API-key path", () => {
  it("is five numbered steps with their own labels", async () => {
    await openApiKeyForm();
    for (const label of [
      "Name this configuration",
      "Choose the provider of the API",
      "Paste the API key",
      "Choose the models",
      "Check the connection",
    ]) {
      expect(screen.getByText(label)).toBeTruthy();
    }
    // the old wall of text is gone
    expect(screen.queryByText(/usually it ends with \/anthropic/)).toBeNull();
    expect(screen.queryByRole("button", { name: /Your command/ })).toBeNull();
  });

  it("saves with the keyring, the preset address and the models the server lists", async () => {
    vi.mocked(endpointModels).mockResolvedValue({
      ok: true,
      listing: true,
      models: ["deepseek-v4.1-flash", "deepseek-v4-pro"],
    });
    vi.mocked(saveConnection).mockResolvedValue({ ...SAVED, id: "deepseek" });
    const { onSaved } = open();

    await chooseType(/Claude Code — with an API key on another server/);
    await choosePreset("DeepSeek");
    // choosing a preset prefills the name only when it is empty
    expect(
      (screen.getByLabelText("Name this configuration") as HTMLInputElement)
        .value
    ).toBe("DeepSeek");
    fireEvent.change(screen.getByLabelText("API key"), {
      target: { value: "sk-secret-value" },
    });
    // nothing to save without a key or a model
    expect(
      (screen.getByRole("button", { name: "Save" }) as HTMLButtonElement)
        .disabled
    ).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Read the models" }));

    const flash = (await screen.findByRole("checkbox", {
      name: "deepseek-v4.1-flash",
    })) as HTMLInputElement;
    fireEvent.click(flash);
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() =>
      expect(saveConnection).toHaveBeenCalledWith({
        id: "deepseek",
        label: "DeepSeek",
        harness: "claude-code",
        endpoint: "https://api.deepseek.com/anthropic",
        models: ["deepseek-v4.1-flash"],
        secret: { keyring: "deepseek" },
        key: "sk-secret-value",
        new_connection: true,
      })
    );
    expect(onSaved).toHaveBeenCalled();
  });

  it("names the preset's variable when no key is pasted", async () => {
    vi.mocked(fetchPresets).mockResolvedValue([
      { ...PRESETS[0], env_found: true },
    ]);
    vi.mocked(endpointModels).mockResolvedValue({
      ok: true,
      listing: true,
      models: ["deepseek-v4.1-flash"],
    });
    vi.mocked(saveConnection).mockResolvedValue({ ...SAVED, id: "deepseek" });
    open();

    await chooseType(/Claude Code — with an API key on another server/);
    await choosePreset("DeepSeek");
    // 13b: the preset's variable is there, so its name is prefilled in a field the user sees
    expect(
      ((await screen.findByLabelText("Variable name")) as HTMLInputElement)
        .value
    ).toBe("DEEPSEEK_API_KEY");
    fireEvent.click(screen.getByRole("button", { name: "Read the models" }));
    fireEvent.click(
      await screen.findByRole("checkbox", { name: "deepseek-v4.1-flash" })
    );
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() =>
      expect(saveConnection).toHaveBeenCalledWith(
        expect.objectContaining({
          secret: { keyring: "deepseek", env_name: "DEEPSEEK_API_KEY" },
          key: null,
        })
      )
    );
  });

  it("asks for a custom address with its one-line note", async () => {
    await openApiKeyForm();
    await choosePreset("Other (custom address)");
    fireEvent.change(screen.getByLabelText("Server URL"), {
      target: { value: "https://my.gateway.test/anthropic" },
    });
    expect(screen.getByText(/Anthropic-compatible address/)).toBeTruthy();
  });

  it("lists the four clusters of MiMo", async () => {
    await openApiKeyForm();
    await choosePreset("MiMo");
    fireEvent.click(screen.getByRole("button", { name: "Endpoint" }));
    const options = await screen.findAllByRole("option");
    const labels = options.map((option) => option.textContent);
    expect(labels).toEqual([
      "Token Plan CN",
      "Token Plan SGP",
      "Token Plan AMS",
      "Pay as you go",
    ]);
  });

  it("shows the case of a failed model read under its button", async () => {
    vi.mocked(endpointModels).mockResolvedValue({
      ok: false,
      listing: false,
      models: [],
      case: "key_refused",
      details: "HTTP 401: invalid api key",
    });
    await openApiKeyForm();
    await choosePreset("DeepSeek");
    fireEvent.change(screen.getByLabelText("API key"), {
      target: { value: "k" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Read the models" }));

    expect(await screen.findByText("The key was refused.")).toBeTruthy();
    // the raw text only behind "Dettagli"
    expect(screen.queryByText(/invalid api key/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Details" }));
    expect(screen.getByText(/invalid api key/)).toBeTruthy();
  });

  it("keeps Verifica disabled without a model, and says which step", async () => {
    await openApiKeyForm();
    expect(
      (
        screen.getByRole("button", {
          name: "Test the connection",
        }) as HTMLButtonElement
      ).disabled
    ).toBe(true);
    expect(
      screen.getByText("Choose at least one model at step 4.")
    ).toBeTruthy();
  });

  it('says how to fix a missing keyring module, never "no keyring"', async () => {
    vi.mocked(keyringStatus).mockResolvedValue({
      available: false,
      kind: "module_missing",
      reason: "No module named 'keyring'",
    });
    await openApiKeyForm();
    expect(
      await screen.findByText(
        /The keyring module is not installed: reinstall chassis/
      )
    ).toBeTruthy();
    expect(screen.queryByText(/No keyring on this system/)).toBeNull();
  });

  it("tests the connection only with a checked model, and names the reason", async () => {
    vi.mocked(endpointModels).mockResolvedValue({
      ok: true,
      listing: true,
      models: ["deepseek-v4.1-flash"],
    });
    vi.mocked(testEndpoint).mockResolvedValue({
      ok: false,
      status: 401,
      error: null,
      case: "key_refused",
      details: "invalid api key",
    });
    open();

    await chooseType(/Claude Code — with an API key on another server/);
    await choosePreset("DeepSeek");
    fireEvent.change(screen.getByLabelText("API key"), {
      target: { value: "k" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Read the models" }));
    fireEvent.click(
      await screen.findByRole("checkbox", { name: "deepseek-v4.1-flash" })
    );
    fireEvent.click(
      screen.getByRole("button", { name: "Test the connection" })
    );

    expect(await screen.findByText("The key was refused.")).toBeTruthy();
    expect(testEndpoint).toHaveBeenCalledWith(
      expect.objectContaining({ model: "deepseek-v4.1-flash" })
    );
  });

  it("does not call a 404 a connection", async () => {
    vi.mocked(endpointModels).mockResolvedValue({
      ok: true,
      listing: true,
      models: ["deepseek-v4.1-flash"],
    });
    vi.mocked(testEndpoint).mockResolvedValue({
      ok: false,
      status: 404,
      error: null,
      case: "wrong_address",
      details: "HTTP 404: not found",
    });
    open();

    await chooseType(/Claude Code — with an API key on another server/);
    await choosePreset("DeepSeek");
    fireEvent.change(screen.getByLabelText("API key"), {
      target: { value: "k" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Read the models" }));
    fireEvent.click(
      await screen.findByRole("checkbox", { name: "deepseek-v4.1-flash" })
    );
    fireEvent.click(
      screen.getByRole("button", { name: "Test the connection" })
    );

    expect(
      await screen.findByText(
        "Wrong address: the server answered 404 / not found."
      )
    ).toBeTruthy();
    expect(screen.queryByText(/Connected/)).toBeNull();
  });
});

describe("AddProviderModal, layout and key source ()", () => {
  it("opens the first step as a compact modal, the next steps as the usual one", async () => {
    open();
    const first = await screen.findByRole("dialog");
    expect(first.classList).toContain("modal--compact");

    await chooseType(/Claude Code — with an API key on another server/);
    expect(screen.getByRole("dialog").classList).not.toContain(
      "modal--compact"
    );
  });

  it("puts the key field on a row like the others, label left", async () => {
    await openApiKeyForm();

    const field = screen.getByLabelText("API key").closest(".field");
    expect(field).toBeTruthy();
    expect(field?.classList).not.toContain("field--stack");
  });

  it("says in an info tip that the key goes to the system keyring", async () => {
    await openApiKeyForm();

    const tip = screen.getByRole("button", { name: "About the key" });
    const bubble = document.getElementById(
      tip.getAttribute("aria-describedby") ?? ""
    );
    expect(bubble?.textContent).toMatch(/system keyring/);
  });

  it("swaps the key form for the variable name, and says what chassis does with it", async () => {
    await openApiKeyForm();

    fireEvent.click(
      screen.getByRole("button", { name: "Or use an environment variable" })
    );

    expect(screen.queryByLabelText("API key")).toBeNull();
    expect(screen.getByLabelText("Variable name")).toBeTruthy();
    expect(screen.getByText(/does not read the key/)).toBeTruthy();
    expect(
      screen.getByRole("button", { name: "About the variable" })
    ).toBeTruthy();

    // back to the key
    fireEvent.click(
      screen.getByRole("button", { name: "Paste a key instead" })
    );
    expect(screen.getByLabelText("API key")).toBeTruthy();
    expect(screen.queryByLabelText("Variable name")).toBeNull();
  });

  it("shows a spinner while the models are read, then the list", async () => {
    let finish: (value: never) => void = () => undefined;
    vi.mocked(endpointModels).mockReturnValue(
      new Promise((resolve) => {
        finish = resolve as (value: never) => void;
      })
    );
    await openApiKeyForm();
    await choosePreset("DeepSeek");
    fireEvent.change(screen.getByLabelText("API key"), {
      target: { value: "k" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Read the models" }));

    expect(screen.getByRole("progressbar", { name: "Reading…" })).toBeTruthy();
    await act(async () => {
      finish({ ok: true, listing: true, models: ["m-1"] } as never);
    });
    expect(screen.queryByRole("progressbar")).toBeNull();
    expect(await screen.findByRole("checkbox", { name: "m-1" })).toBeTruthy();
  });

  it("shows a spinner while the server is tested, then a green or red dot", async () => {
    vi.mocked(endpointModels).mockResolvedValue({
      ok: true,
      listing: true,
      models: ["m-1"],
    });
    let finish: (value: never) => void = () => undefined;
    vi.mocked(testEndpoint).mockReturnValue(
      new Promise((resolve) => {
        finish = resolve as (value: never) => void;
      })
    );
    await openApiKeyForm();
    await choosePreset("DeepSeek");
    fireEvent.change(screen.getByLabelText("API key"), {
      target: { value: "k" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Read the models" }));
    fireEvent.click(await screen.findByRole("checkbox", { name: "m-1" }));
    fireEvent.click(
      screen.getByRole("button", { name: "Test the connection" })
    );

    expect(screen.getByRole("progressbar", { name: "Testing…" })).toBeTruthy();
    await act(async () => {
      finish({ ok: false, case: "unreachable", details: null } as never);
    });
    const down = await screen.findByText("Not connected");
    expect(
      down.closest(".conn")?.querySelector(".status-dot.is-down")
    ).toBeTruthy();
  });

  it("keeps password managers off the key, the variable name and the name fields", async () => {
    await openApiKeyForm();

    const name = screen.getByLabelText("Name this configuration");
    const key = screen.getByLabelText("API key");
    for (const input of [name, key]) {
      expect(input.getAttribute("autocomplete")).toBe("off");
      expect(input.hasAttribute("data-bwignore")).toBe(true);
    }

    fireEvent.click(
      screen.getByRole("button", { name: "Or use an environment variable" })
    );
    const variable = screen.getByLabelText("Variable name");
    expect(variable.getAttribute("autocomplete")).toBe("off");
    expect(variable.hasAttribute("data-bwignore")).toBe(true);

    await choosePreset("Other (custom address)");
    const url = screen.getByLabelText("Server URL");
    expect(url.getAttribute("autocomplete")).toBe("off");
    expect(url.hasAttribute("data-bwignore")).toBe(true);
  });
});
