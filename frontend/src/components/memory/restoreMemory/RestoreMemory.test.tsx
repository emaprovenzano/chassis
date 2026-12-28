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
import * as api from "@/api/MemoryApi";
import { ApiError } from "@/api/config/apiClient";
import { chooseFolder, folderDialogAvailable } from "@/api/ProjectsApi";
import i18n from "@/libs/lang/i18n";
import RestoreMemory from "@/components/memory/restoreMemory/RestoreMemory";

vi.mock("@/api/MemoryApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/api/MemoryApi")>()),
  listBackup: vi.fn(),
  restoreBackup: vi.fn(),
}));
vi.mock("@/api/ProjectsApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/api/ProjectsApi")>()),
  chooseFolder: vi.fn(),
  folderDialogAvailable: vi.fn(),
}));

const rows = [
  {
    branch: "user",
    kind: "user" as const,
    id: "",
    name: "",
    updated: "2026-11-01T10:00:00+00:00",
  },
  {
    branch: "project/shop-abc123",
    kind: "project" as const,
    id: "shop-abc123",
    name: "Shop",
    updated: "2026-10-01T10:00:00+00:00",
  },
];

beforeEach(() => {
  vi.mocked(folderDialogAvailable).mockResolvedValue({ available: true });
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("RestoreMemory feedback", () => {
  it("shows a spinner while searching and while restoring, then the outcome", async () => {
    let found: (value: typeof rows) => void = () => {};
    vi.mocked(api.listBackup).mockReturnValue(
      new Promise((resolve) => (found = resolve))
    );
    let restored: (value: {
      user: boolean;
      projects: string[];
    }) => void = () => {};
    vi.mocked(api.restoreBackup).mockReturnValue(
      new Promise((resolve) => (restored = resolve))
    );
    render(
      <RestoreMemory
        initialSource="git@host:me/backup.git"
        onRestored={() => undefined}
        onCancel={() => undefined}
      />
    );
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    expect(
      await screen.findByRole("progressbar", { name: "Searching…" })
    ).toBeTruthy();
    found(rows);
    await screen.findByText("Shop");
    expect(screen.queryByRole("progressbar")).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Restore" }));
    expect(
      await screen.findByRole("progressbar", { name: "Restoring…" })
    ).toBeTruthy();
    restored({ user: true, projects: [] });
    expect((await screen.findByRole("status")).textContent).toContain(
      "User memory restored."
    );
  });

  it("asks before replacing a user memory that has content of its own", async () => {
    vi.mocked(api.listBackup).mockResolvedValue([
      { ...rows[0], has_content: true },
      rows[1],
    ]);
    vi.mocked(api.restoreBackup).mockResolvedValue({
      user: true,
      projects: [],
    });
    render(
      <RestoreMemory
        initialSource="git@host:me/backup.git"
        onRestored={() => undefined}
        onCancel={() => undefined}
      />
    );
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    expect(await screen.findByText(/content of its own/)).toBeTruthy();
    const restore = () =>
      screen.getByRole("button", { name: "Restore" }) as HTMLButtonElement;
    expect(restore().disabled).toBe(true);

    fireEvent.click(
      screen.getByRole("checkbox", { name: "Replace the user memory" })
    );
    expect(restore().disabled).toBe(false);
    fireEvent.click(restore());
    await waitFor(() =>
      expect(api.restoreBackup).toHaveBeenCalledWith(
        "git@host:me/backup.git",
        ["user"],
        true
      )
    );
  });
});

describe("RestoreMemory", () => {
  it("searches the repository and restores the user memory only, with no checkboxes", async () => {
    vi.mocked(api.listBackup).mockResolvedValue(rows);
    vi.mocked(api.restoreBackup).mockResolvedValue({
      user: true,
      projects: [],
    });
    const onRestored = vi.fn();
    render(
      <RestoreMemory
        initialSource="git@host:me/backup.git"
        onRestored={onRestored}
        onCancel={() => undefined}
      />
    );
    const restore = screen.getByRole("button", { name: "Restore" });
    expect((restore as HTMLButtonElement).disabled).toBe(true);

    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    await screen.findByText("Shop");
    expect(api.listBackup).toHaveBeenCalledWith("git@host:me/backup.git");
    expect(screen.queryAllByRole("checkbox")).toHaveLength(0);

    fireEvent.click(screen.getByRole("button", { name: "Restore" }));
    await waitFor(() => expect(onRestored).toHaveBeenCalled());
    expect(api.restoreBackup).toHaveBeenCalledWith(
      "git@host:me/backup.git",
      ["user"],
      false
    );
    expect(await screen.findByRole("status")).toBeTruthy();
  });

  it("says why when the server refuses", async () => {
    vi.mocked(api.listBackup).mockRejectedValue(new Error("not a repository"));
    render(
      <RestoreMemory
        initialSource="nowhere"
        onRestored={() => undefined}
        onCancel={() => undefined}
      />
    );
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    expect((await screen.findByRole("alert")).textContent).toBe(
      "not a repository"
    );
  });

  it("looks in a file when that is chosen", async () => {
    vi.mocked(api.listBackup).mockResolvedValue([]);
    render(
      <RestoreMemory onRestored={() => undefined} onCancel={() => undefined} />
    );
    fireEvent.click(screen.getByRole("radio", { name: /From a backup file/ }));
    fireEvent.change(screen.getByLabelText("Backup file"), {
      target: { value: "/tmp/all.bundle" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    await screen.findByText("No memory found there.");
    expect(api.listBackup).toHaveBeenCalledWith("/tmp/all.bundle");
  });
});

function renderFromFile(onCancel = vi.fn()) {
  render(<RestoreMemory onRestored={vi.fn()} onCancel={onCancel} />);
  fireEvent.click(screen.getByRole("radio", { name: /From a backup file/ }));
  return onCancel;
}

describe("RestoreMemory from a file and its end", () => {
  it("chooses the backup file with the OS dialog and searches it at once", async () => {
    vi.mocked(api.listBackup).mockResolvedValue(rows);
    vi.mocked(chooseFolder).mockResolvedValue({
      available: true,
      path: "/home/a/mem.bundle",
    });
    renderFromFile();
    fireEvent.click(
      await screen.findByRole("button", { name: "Choose file…" })
    );
    await waitFor(() => expect(chooseFolder).toHaveBeenCalledWith(true));
    await waitFor(() =>
      expect(api.listBackup).toHaveBeenCalledWith("/home/a/mem.bundle")
    );
    expect(
      (screen.getByLabelText("Backup file") as HTMLInputElement).value
    ).toBe("/home/a/mem.bundle");
    expect(await screen.findByText("Shop")).toBeTruthy();
  });

  it("keeps only the typed path when the machine has no dialog", async () => {
    vi.mocked(folderDialogAvailable).mockResolvedValue({ available: false });
    renderFromFile();
    await waitFor(() => expect(folderDialogAvailable).toHaveBeenCalled());
    expect(screen.queryByRole("button", { name: "Choose file…" })).toBeNull();
    expect(screen.getByLabelText("Backup file")).toBeTruthy();
  });

  it("shows the end as a status block and Close as the one action left", async () => {
    vi.mocked(api.listBackup).mockResolvedValue(rows);
    vi.mocked(api.restoreBackup).mockResolvedValue({
      user: true,
      projects: [],
      already: ["a", "b", "c"],
    });
    const onCancel = renderFromFile();
    fireEvent.change(screen.getByLabelText("Backup file"), {
      target: { value: "/m.bundle" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    fireEvent.click(await screen.findByRole("button", { name: "Restore" }));

    const block = await screen.findByRole("status");
    expect(within(block).getByText("Restore complete")).toBeTruthy();
    expect(within(block).getByText(/User memory restored\./)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Restore" })).toBeNull();
    const close = screen.getByRole("button", { name: "Close" });
    expect(close.className).toContain("button--primary");
    fireEvent.click(close);
    expect(onCancel).toHaveBeenCalledTimes(1);
  });

  it("shows a failed restore in red with the reason", async () => {
    vi.mocked(api.listBackup).mockResolvedValue(rows);
    vi.mocked(api.restoreBackup).mockRejectedValue(
      new Error("the user memory already has content of its own")
    );
    renderFromFile();
    fireEvent.change(screen.getByLabelText("Backup file"), {
      target: { value: "/m.bundle" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    fireEvent.click(await screen.findByRole("button", { name: "Restore" }));
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("already has content of its own");
    expect(alert.className).toContain("banner--danger");
  });
});

describe("RestoreMemory errors", () => {
  it("shows the coded recap of an API error", async () => {
    vi.mocked(api.listBackup).mockRejectedValue(
      new ApiError(400, "the technical sentence", {
        detail: {
          code: "model_not_offered",
          params: { connection: "OpenCode", model: "DeepSeek V4.1 Flash" },
          message: "the technical sentence",
        },
      })
    );
    render(
      <RestoreMemory
        initialSource="git@host:me/backup.git"
        onRestored={vi.fn()}
        onCancel={vi.fn()}
      />
    );
    fireEvent.click(screen.getByRole("button", { name: "Search" }));

    expect(
      await screen.findByText(
        i18n.t("common:errors.model_not_offered", {
          connection: "OpenCode",
          model: "DeepSeek V4.1 Flash",
        })
      )
    ).toBeTruthy();
  });

  it("shows the message of a plain error", async () => {
    vi.mocked(api.listBackup).mockRejectedValue(new Error("boom"));
    render(
      <RestoreMemory
        initialSource="git@host:me/backup.git"
        onRestored={vi.fn()}
        onCancel={vi.fn()}
      />
    );
    fireEvent.click(screen.getByRole("button", { name: "Search" }));

    expect(await screen.findByText("boom")).toBeTruthy();
  });
});
