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
import type { EditorOption } from "@/globals/ts/types/DataInterfaces";
import { getEditors } from "@/services/SettingsService";
import { setLanguage } from "@/libs/lang/i18n";
import EditorPicker from "./EditorPicker";

vi.mock("@/services/SettingsService", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/services/SettingsService")>()),
  getEditors: vi.fn(),
}));

const EDITORS: EditorOption[] = [
  { command: "/usr/bin/code", label: "VS Code", icon: "" },
  { command: "/usr/bin/zed", label: "Zed", icon: "" },
];

beforeEach(async () => {
  vi.mocked(getEditors).mockReset().mockResolvedValue(EDITORS);
  await setLanguage("en");
});
afterEach(cleanup);

describe("EditorPicker", () => {
  it("shows the dropdown trigger with the placeholder while nothing is chosen", () => {
    render(<EditorPicker label="Default editor" value="" onChange={vi.fn()} />);

    const trigger = screen.getByRole("button", { name: "Default editor" });
    expect(trigger.className).toContain("dd");
    expect(trigger.className).toContain("select");
    expect(within(trigger).getByText("Choose editor").className).toContain(
      "select__label--placeholder"
    );
    expect(trigger.getAttribute("title")).toBeNull();
  });

  it("offers the detected editors in its popup, reading them at every open", async () => {
    render(<EditorPicker label="Default editor" value="" onChange={vi.fn()} />);

    fireEvent.click(screen.getByRole("button", { name: "Default editor" }));

    expect(await screen.findByRole("button", { name: "VS Code" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Zed" })).toBeTruthy();
    expect(getEditors).toHaveBeenCalledTimes(2); // once for the trigger, once at the open
  });

  it("shows a spinner and a message while the detection runs", async () => {
    let answer: (editors: EditorOption[]) => void = () => undefined;
    vi.mocked(getEditors).mockImplementation(
      () => new Promise((resolve) => (answer = resolve))
    );
    render(<EditorPicker label="Default editor" value="" onChange={vi.fn()} />);

    fireEvent.click(screen.getByRole("button", { name: "Default editor" }));

    expect(screen.getByText("Looking for the installed editors…")).toBeTruthy();
    expect(screen.getByRole("progressbar")).toBeTruthy();

    answer(EDITORS);
    expect(await screen.findByRole("button", { name: "Zed" })).toBeTruthy();
  });

  it("chooses an editor and closes the popup", async () => {
    const onChange = vi.fn();
    render(
      <EditorPicker label="Default editor" value="" onChange={onChange} />
    );

    fireEvent.click(screen.getByRole("button", { name: "Default editor" }));
    fireEvent.click(await screen.findByRole("button", { name: "Zed" }));

    expect(onChange).toHaveBeenCalledWith("/usr/bin/zed");
    await waitFor(() =>
      expect(screen.queryByText("Choose the editor")).toBeNull()
    );
  });

  it("shows the chosen editor in the trigger, with the command as its tooltip, and no pencil", async () => {
    render(
      <EditorPicker
        label="Default editor"
        value="/usr/bin/code"
        onChange={vi.fn()}
      />
    );

    const trigger = screen.getByRole("button", { name: "Default editor" });
    expect(await within(trigger).findByText("VS Code")).toBeTruthy();
    expect(trigger.getAttribute("title")).toBe("/usr/bin/code");
    expect(screen.queryByRole("button", { name: "Change editor" })).toBeNull();
    expect(screen.queryByRole("button", { name: /Change editor:/ })).toBeNull();
  });

  it("marks the current one when the popup opens", async () => {
    render(
      <EditorPicker
        label="Default editor"
        value="/usr/bin/code"
        onChange={vi.fn()}
      />
    );

    fireEvent.click(screen.getByRole("button", { name: "Default editor" }));

    const current = await screen.findByRole("button", { name: "VS Code" });
    expect(current.className).toContain("sel");
  });

  it("says when no editor is installed on this machine", async () => {
    vi.mocked(getEditors).mockResolvedValue([]);
    render(<EditorPicker label="Default editor" value="" onChange={vi.fn()} />);

    fireEvent.click(screen.getByRole("button", { name: "Default editor" }));

    expect(
      await screen.findByText("No editor found on this machine.")
    ).toBeTruthy();
  });

  it("shows the stored command when this machine does not have that editor", () => {
    render(
      <EditorPicker
        label="Default editor"
        value="xdg-open"
        onChange={vi.fn()}
      />
    );

    const trigger = screen.getByRole("button", { name: "Default editor" });
    expect(within(trigger).getByText("xdg-open")).toBeTruthy();
  });
});
