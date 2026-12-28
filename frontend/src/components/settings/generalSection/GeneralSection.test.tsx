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
import { fetchAppSettings } from "@/services/ProjectsService";
import {
  announceAppSettings,
  saveAppSetting,
} from "@/services/AppSettingsService";
import { getEditors } from "@/services/SettingsService";
import { showErrorToast } from "@/utils/feedback/ToastUtils";
import { setLanguage } from "@/libs/lang/i18n";
import GeneralSection from "./GeneralSection";

vi.mock("@/services/ProjectsService", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/services/ProjectsService")>()),
  fetchAppSettings: vi.fn(),
}));
vi.mock("@/services/AppSettingsService", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/services/AppSettingsService")>()),
  saveAppSetting: vi.fn(),
  announceAppSettings: vi.fn(),
}));
vi.mock("@/services/SettingsService", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/services/SettingsService")>()),
  getEditors: vi.fn(),
}));
vi.mock("@/utils/feedback/ToastUtils", () => ({
  showErrorToast: vi.fn(),
  showSuccessToast: vi.fn(),
  showWarnToast: vi.fn(),
}));

const EDITORS = [
  { command: "/usr/bin/code", label: "VS Code", icon: "" },
  { command: "/usr/bin/zed", label: "Zed", icon: "" },
];

beforeEach(async () => {
  vi.mocked(fetchAppSettings)
    .mockReset()
    .mockResolvedValue({
      editor: { command: "", resolved: "/usr/bin/code" },
    } as never);
  vi.mocked(getEditors).mockReset().mockResolvedValue(EDITORS);
  vi.mocked(saveAppSetting).mockReset();
  vi.mocked(announceAppSettings).mockReset();
  vi.mocked(showErrorToast).mockReset();
  await setLanguage("en");
});
afterEach(cleanup);

describe("GeneralSection editor", () => {
  it("saves the editor chosen in the popup", async () => {
    render(<GeneralSection theme="dark" userName="Ada" />);

    fireEvent.click(await screen.findByRole("button", { name: "Editor" }));
    fireEvent.click(await screen.findByRole("button", { name: "Zed" }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() =>
      expect(saveAppSetting).toHaveBeenCalledWith({ editor: "/usr/bin/zed" })
    );
    expect(announceAppSettings).toHaveBeenCalled();
  });

  it("is a card of its own, with the note under the editor", async () => {
    render(<GeneralSection theme="dark" userName="Ada" />);

    const card = screen.getByRole("region", { name: "Default editor" });
    expect(within(card).getByRole("button", { name: "Editor" })).toBeTruthy();
    expect(
      within(card).getByText("It travels with the user memory.")
    ).toBeTruthy();
  });

  it("shows the chosen editor in its trigger, with no pencil", async () => {
    vi.mocked(fetchAppSettings).mockResolvedValue({
      editor: { command: "/usr/bin/code", resolved: "/usr/bin/code" },
    } as never);
    render(<GeneralSection theme="dark" userName="Ada" />);

    const trigger = screen.getByRole("button", { name: "Editor" });
    expect(await within(trigger).findByText("VS Code")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Change editor" })).toBeNull();
    expect(screen.queryByText("Command")).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("marks a saved editor this machine does not have, named from the data", async () => {
    vi.mocked(fetchAppSettings).mockResolvedValue({
      editor: { command: "/usr/bin/gone", resolved: null },
    } as never);
    render(<GeneralSection theme="dark" userName="Ada" />);

    expect(
      await screen.findByText("/usr/bin/gone is not installed on this machine.")
    ).toBeTruthy();
    expect(showErrorToast).toHaveBeenCalled();
  });
});
