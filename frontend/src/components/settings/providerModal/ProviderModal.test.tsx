// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  fetchPresets,
  keyringStatus,
  listHarnesses,
  refreshConnectionModels,
  saveConnection,
} from "@/api/SessionsApi";
import { runHarnessUpdate } from "@/services/HarnessUpdatesService";
import type {
  ConnectionInfo,
  HarnessUpdate,
} from "@/globals/ts/types/ResInterfaces";
import { pickOption, selectText } from "@/testing/select";
import ProviderModal from "./ProviderModal";

vi.mock("@/api/SessionsApi", () => ({
  fetchPresets: vi.fn(),
  keyringStatus: vi.fn(),
  listHarnesses: vi.fn(),
  connectionSecretStatus: vi.fn(),
  saveConnection: vi.fn(),
  refreshConnectionModels: vi.fn(),
  setConnectionSecret: vi.fn(),
}));

vi.mock("@/services/HarnessUpdatesService", () => ({
  runHarnessUpdate: vi.fn(),
}));

const CONNECTION: ConnectionInfo = {
  id: "opencode",
  label: "OpenCode",
  harness: "opencode",
  harness_label: "OpenCode",
  models: ["a/b", "c/d"],
  available: true,
  reason: null,
  efforts: { "a/b": ["low", "high"], "c/d": ["low", "medium", "max"] },
};

function renderModal(
  connection: ConnectionInfo = CONNECTION,
  onSaved = vi.fn(),
  update: HarnessUpdate | null = null
) {
  vi.mocked(keyringStatus).mockResolvedValue({ available: true } as never);
  vi.mocked(fetchPresets).mockResolvedValue([]);
  vi.mocked(listHarnesses).mockResolvedValue([]);
  vi.mocked(saveConnection).mockResolvedValue(connection);
  render(
    <ProviderModal
      connection={connection}
      color="#112233"
      update={update}
      onCancel={vi.fn()}
      onSaved={onSaved}
    />
  );
  return onSaved;
}

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("ProviderModal saved list", () => {
  it("says when the model list is the saved one", () => {
    renderModal({ ...CONNECTION, models_stale: true });

    expect(screen.getByText("The model list was not refreshed.")).toBeTruthy();
  });
});

describe("ProviderModal default model and effort", () => {
  it("shows what is stored and offers the efforts of the chosen model", () => {
    renderModal({ ...CONNECTION, default_model: "c/d", default_effort: "max" });

    expect(selectText("Default model")).toBe("d");
    expect(selectText("Default effort")).toBe("Max");
  });

  it("saves the chosen default model and effort", async () => {
    const onSaved = renderModal();

    pickOption("Default model", "d");
    pickOption("Default effort", "Medium");
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(onSaved).toHaveBeenCalled());
    expect(saveConnection).toHaveBeenCalledWith({
      id: "opencode",
      models: ["a/b", "c/d"],
      default_model: "c/d",
      default_effort: "medium",
    });
  });
});

describe("ProviderModal list and default together", () => {
  it("saves the default picked in the same edit as the list", async () => {
    const onSaved = renderModal({
      ...CONNECTION,
      models: ["a/b"],
      available_models: ["a/b", "c/d"],
    });

    fireEvent.click(screen.getByRole("checkbox", { name: "d" }));
    pickOption("Default model", "d");
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(onSaved).toHaveBeenCalled());
    expect(saveConnection).toHaveBeenCalledWith(
      expect.objectContaining({
        models: ["a/b", "c/d"],
        default_model: "c/d",
      })
    );
  });

  it("leaves the default empty and blocks Save when the stored one leaves the list", async () => {
    const onSaved = renderModal({
      ...CONNECTION,
      default_model: "a/b",
      default_effort: "high",
    });
    const save = screen.getByRole("button", {
      name: "Save",
    }) as HTMLButtonElement;

    fireEvent.click(screen.getByRole("checkbox", { name: "b" }));
    expect(selectText("Default model")).toBe("Choose a model");
    expect(
      screen.getByText(
        "This model is no longer available: pick an existing one."
      )
    ).toBeTruthy();
    expect(save.disabled).toBe(true);

    pickOption("Default model", "d");
    expect(save.disabled).toBe(false);
    fireEvent.click(save);

    await waitFor(() => expect(onSaved).toHaveBeenCalled());
    expect(saveConnection).toHaveBeenCalledWith(
      expect.objectContaining({ models: ["c/d"], default_model: "c/d" })
    );
  });

  it("blocks Save when the stored default is not in the saved list at all", () => {
    renderModal({ ...CONNECTION, default_model: "gone/x" });

    expect(
      screen.getByText(
        "This model is no longer available: pick an existing one."
      )
    ).toBeTruthy();
  });

  it("lets a provider that never had a default save without picking one", async () => {
    const onSaved = renderModal({
      ...CONNECTION,
      models: ["a/b"],
      available_models: ["a/b", "c/d"],
    });

    fireEvent.click(screen.getByRole("checkbox", { name: "d" }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(onSaved).toHaveBeenCalled());
    expect(saveConnection).toHaveBeenCalledWith({
      id: "opencode",
      models: ["a/b", "c/d"],
    });
  });
});

describe("ProviderModal unavailable models", () => {
  it("unchecks a model the agent no longer offers and lets Save drop it", async () => {
    const onSaved = renderModal({
      ...CONNECTION,
      models: ["a/b", "old/x"],
      offered_models: ["a/b", "c/d"],
    });

    const gone = screen.getByRole("checkbox", {
      name: /^x/,
    }) as HTMLInputElement;
    expect(gone.checked).toBe(false);
    expect(gone.disabled).toBe(true);
    expect(screen.getByText("Not available")).toBeTruthy();
    expect(
      screen.getByText(
        "OpenCode no longer offers 1 model: Save removes it from the list."
      )
    ).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(onSaved).toHaveBeenCalled());
    expect(saveConnection).toHaveBeenCalledWith({
      id: "opencode",
      models: ["a/b"],
    });
  });

  it("follows a new model list that arrives while it is open (after a CLI update)", () => {
    vi.mocked(keyringStatus).mockResolvedValue({ available: true } as never);
    vi.mocked(fetchPresets).mockResolvedValue([]);
    vi.mocked(listHarnesses).mockResolvedValue([]);
    const modal = (connection: ConnectionInfo) => (
      <ProviderModal
        connection={connection}
        color="#112233"
        onCancel={vi.fn()}
        onSaved={vi.fn()}
      />
    );
    const { rerender } = render(
      modal({ ...CONNECTION, offered_models: ["a/b", "c/d"] })
    );
    rerender(modal({ ...CONNECTION, offered_models: ["a/b", "e/f"] }));

    expect(screen.getByRole("checkbox", { name: "f" })).toBeTruthy();
    expect(
      (screen.getByRole("checkbox", { name: /^d/ }) as HTMLInputElement).checked
    ).toBe(false);
    expect(
      (screen.getByRole("button", { name: "Save" }) as HTMLButtonElement)
        .disabled
    ).toBe(false);
  });

  it("drops the models the agent no longer offers when the list is refreshed", async () => {
    const onSaved = renderModal({
      ...CONNECTION,
      models: ["a/b", "old/x"],
      offered_models: ["a/b", "old/x"],
    });
    const save = screen.getByRole("button", {
      name: "Save",
    }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);

    vi.mocked(refreshConnectionModels).mockResolvedValueOnce({
      ...CONNECTION,
      models: ["a/b", "old/x"],
      offered_models: ["a/b", "c/d"],
    });
    fireEvent.click(screen.getByRole("button", { name: "Refresh models" }));

    await waitFor(() => expect(save.disabled).toBe(false));
    expect(screen.getByText("Not available")).toBeTruthy();
    fireEvent.click(save);
    await waitFor(() => expect(onSaved).toHaveBeenCalled());
    expect(saveConnection).toHaveBeenCalledWith(
      expect.objectContaining({ models: ["a/b"] })
    );
  });
});

describe("ProviderModal refresh models", () => {
  it("spins, then says when the list is new and when nothing changed", async () => {
    renderModal({ ...CONNECTION, available_models: ["a/b", "c/d"] });
    let answer!: (value: ConnectionInfo) => void;
    vi.mocked(refreshConnectionModels).mockReturnValueOnce(
      new Promise((resolve) => (answer = resolve))
    );
    fireEvent.click(screen.getByRole("button", { name: "Refresh models" }));
    expect(screen.getByRole("progressbar")).toBeTruthy();
    answer({ ...CONNECTION, available_models: ["a/b", "c/d", "e/f"] });
    expect(await screen.findByText("Updated just now · 3 models")).toBeTruthy();
    expect(screen.getByText("f")).toBeTruthy();

    vi.mocked(refreshConnectionModels).mockResolvedValueOnce({
      ...CONNECTION,
      available_models: ["a/b", "c/d", "e/f"],
    });
    fireEvent.click(screen.getByRole("button", { name: "Refresh models" }));
    expect(
      await screen.findByText("Updated just now · 3 models (no change)")
    ).toBeTruthy();
  });

  it("shows the readable error and keeps the list", async () => {
    renderModal();
    vi.mocked(refreshConnectionModels).mockRejectedValueOnce(
      new Error("The agent did not answer")
    );
    fireEvent.click(screen.getByRole("button", { name: "Refresh models" }));
    expect(await screen.findByText("The agent did not answer")).toBeTruthy();
    expect(screen.getAllByText("b").length).toBeGreaterThan(0);
  });
});

describe("ProviderModal login line", () => {
  it("says the login expired and how to renew it, for a subscription connection", async () => {
    vi.mocked(keyringStatus).mockResolvedValue({ available: true } as never);
    vi.mocked(fetchPresets).mockResolvedValue([]);
    vi.mocked(listHarnesses).mockResolvedValue([
      {
        id: "opencode",
        label: "OpenCode",
        installed: true,
        missing: [],
        verified: true,
        supports_endpoint: false,
        login_hint: "opencode auth login",
        configured: [],
        login_state: "expired",
        login_expires: "2026-11-23T10:00:00Z",
      },
    ]);
    render(
      <ProviderModal
        connection={CONNECTION}
        color="#112233"
        onCancel={vi.fn()}
        onSaved={vi.fn()}
      />
    );
    expect(await screen.findByText(/Login expired on/)).toBeTruthy();
    expect(screen.getByText("opencode auth login")).toBeTruthy();
  });

  it("shows no login line for an API-key connection", async () => {
    renderModal({ ...CONNECTION, endpoint: "https://x.example.test/a" });
    await waitFor(() => expect(fetchPresets).toHaveBeenCalled());
    expect(listHarnesses).not.toHaveBeenCalled();
  });
});

describe("ProviderModal CLI update", () => {
  const UPDATE = {
    harness: "opencode",
    label: "OpenCode",
    installed: "1.2.3",
    latest: "1.4.0",
    available: true,
    method: "npm",
    command: ["npm", "install", "-g", "opencode-ai@latest"],
    checked_at: "2026-12-05T10:00:00Z",
    status: "idle",
    exit_code: null,
    log_path: null,
  };

  it("shows the installed and latest versions, the command and the update button", async () => {
    renderModal(CONNECTION, vi.fn(), UPDATE);

    expect(await screen.findByText(/current \(1\.2\.3\)/)).toBeTruthy();
    expect(screen.getByText("npm install -g opencode-ai@latest")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Update" })).toBeTruthy();
  });

  it("runs the updater and hides the banner when it is done", async () => {
    vi.mocked(runHarnessUpdate).mockResolvedValue({
      ...UPDATE,
      available: false,
      status: "done",
      exit_code: 0,
    });
    renderModal(CONNECTION, vi.fn(), UPDATE);

    fireEvent.click(await screen.findByRole("button", { name: "Update" }));

    await waitFor(() =>
      expect(runHarnessUpdate).toHaveBeenCalledWith(
        "opencode",
        expect.any(AbortSignal)
      )
    );
    await waitFor(() =>
      expect(screen.queryByText(/current \(1\.2\.3\)/)).toBeNull()
    );
  });

  it("shows the coded recap and the log when the update fails", async () => {
    vi.mocked(runHarnessUpdate).mockResolvedValue({
      ...UPDATE,
      status: "failed",
      exit_code: 1,
      log_path: "/state/logs/update-opencode.log",
    });
    renderModal(CONNECTION, vi.fn(), UPDATE);

    fireEvent.click(await screen.findByRole("button", { name: "Update" }));

    expect(
      await screen.findByText(/could not be updated: details in the log/)
    ).toBeTruthy();
    expect(screen.getByText(/update-opencode\.log/)).toBeTruthy();
  });

  it("offers only the docs link when chassis does not know how to update it", async () => {
    renderModal(
      { ...CONNECTION, docs_url: "https://opencode.ai/docs" },
      vi.fn(),
      { ...UPDATE, method: "unknown", command: [] }
    );

    expect(await screen.findByText(/current \(1\.2\.3\)/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Update" })).toBeNull();
    expect(screen.getByRole("link", { name: "Documentation" })).toBeTruthy();
  });

  it("shows an admin install as a note and its command, with no button", async () => {
    renderModal(CONNECTION, vi.fn(), {
      ...UPDATE,
      method: "npm_admin",
      command: ["sudo", "npm", "install", "-g", "opencode-ai@latest"],
    });

    expect(await screen.findByText(/current \(1\.2\.3\)/)).toBeTruthy();
    expect(
      screen.getByText(/installed with administrator rights/)
    ).toBeTruthy();
    expect(
      screen.getByText("sudo npm install -g opencode-ai@latest")
    ).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Update" })).toBeNull();
  });
});
