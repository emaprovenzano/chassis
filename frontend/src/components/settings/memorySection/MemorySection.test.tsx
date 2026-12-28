// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fetchAppSettings, putAppSettings } from "@/services/ProjectsService";
import { fetchBackup, fetchRemote, fetchSync } from "@/services/MemoryService";
import { pickOption, selectText } from "@/testing/select";
import { setLanguage } from "@/libs/lang/i18n";
import MemorySection from "./MemorySection";

vi.mock("@/services/ProjectsService", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/services/ProjectsService")>()),
  fetchAppSettings: vi.fn(),
  putAppSettings: vi.fn(),
}));
vi.mock("@/services/MemoryService", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/services/MemoryService")>()),
  fetchBackup: vi.fn(),
  fetchRemote: vi.fn(),
  fetchSync: vi.fn(),
}));

const SETTINGS = {
  language: "en",
  user_name: "Ada",
  memory: {
    remote: "",
    push: "manual",
    backup: "git@example.com:me/mem.git",
    backup_dir: "",
  },
  extraction: { enabled: false },
};

const BACKUP = {
  backup: "git@example.com:me/mem.git",
  backup_dir: "",
  export_name: "chassis-memory.bundle",
  stores: [],
  registered: [],
  restorable: [],
};

beforeEach(async () => {
  vi.mocked(fetchAppSettings)
    .mockReset()
    .mockResolvedValue(SETTINGS as never);
  vi.mocked(putAppSettings)
    .mockReset()
    .mockResolvedValue(SETTINGS as never);
  vi.mocked(fetchBackup)
    .mockReset()
    .mockResolvedValue(BACKUP as never);
  vi.mocked(fetchSync)
    .mockReset()
    .mockResolvedValue({ user: { remote: "", unpushed: 0 } } as never);
  vi.mocked(fetchRemote)
    .mockReset()
    .mockResolvedValue({ ok: true, ahead: 0, behind: 0, error: null } as never);
  await setLanguage("en");
});
afterEach(cleanup);

describe("memory push mode", () => {
  it("shows the mode in force and saves the chosen one with the memory settings", async () => {
    render(<MemorySection />);
    expect(await screen.findByText("Pushing memories")).toBeTruthy();
    expect(selectText("When")).toBe("By hand");
    expect(
      screen.getByText("Memories are pushed only when you press Push.")
    ).toBeTruthy();

    pickOption("When", "Automatically (after each save)");
    expect(
      screen.getByText(
        "A memory is pushed a couple of minutes after each change."
      )
    ).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(putAppSettings).toHaveBeenCalled());
    expect(vi.mocked(putAppSettings).mock.calls[0][0]).toMatchObject({
      memory: { push: "auto" },
    });
  });
});
