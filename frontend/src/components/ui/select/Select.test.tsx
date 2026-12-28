// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import Select from "./Select";

afterEach(cleanup);

const LABEL = "Pick";
const OPTIONS = [
  { value: "a", label: "Alpha" },
  { value: "b", label: "Bravo" },
  { value: "c", label: "Charlie", disabled: true },
];

function renderSelect(value = "a", onChange = vi.fn()) {
  render(
    <Select label={LABEL} value={value} options={OPTIONS} onChange={onChange} />
  );
  return { onChange, trigger: screen.getByRole("button", { name: LABEL }) };
}

function panel(): HTMLElement {
  return screen.getByRole("listbox", { name: LABEL });
}

describe("Select", () => {
  it("is a button with the chosen label that opens a listbox on click", () => {
    const { trigger } = renderSelect();
    expect(trigger.getAttribute("aria-haspopup")).toBe("listbox");
    expect(trigger.getAttribute("aria-expanded")).toBe("false");
    expect(trigger.textContent).toContain("Alpha");

    fireEvent.click(trigger);

    expect(trigger.getAttribute("aria-expanded")).toBe("true");
    const options = within(panel()).getAllByRole("option");
    expect(options.map((item) => item.textContent)).toEqual([
      "Alpha",
      "Bravo",
      "Charlie",
    ]);
    // the selected one is marked and carries the check
    expect(options[0].getAttribute("aria-selected")).toBe("true");
    expect(options[0].querySelector(".select__check")).toBeTruthy();
    expect(options[1].getAttribute("aria-selected")).toBe("false");
  });

  it("picks an option, closes and gives the focus back to the trigger", () => {
    const { onChange, trigger } = renderSelect();
    fireEvent.click(trigger);
    fireEvent.click(within(panel()).getByRole("option", { name: "Bravo" }));

    expect(onChange).toHaveBeenCalledWith("b");
    expect(screen.queryByRole("listbox")).toBeNull();
    expect(document.activeElement).toBe(trigger);
  });

  it("closes on Escape without changing anything", () => {
    const { onChange, trigger } = renderSelect();
    fireEvent.click(trigger);
    fireEvent.keyDown(trigger, { key: "Escape" });

    expect(screen.queryByRole("listbox")).toBeNull();
    expect(onChange).not.toHaveBeenCalled();
    expect(document.activeElement).toBe(trigger);
  });

  it("opens and picks with the keyboard, skipping the disabled options", () => {
    const { onChange, trigger } = renderSelect("b");
    fireEvent.keyDown(trigger, { key: "Enter" });
    expect(panel()).toBeTruthy();

    // from Bravo the next item is Charlie, which is disabled: the arrow wraps to Alpha
    fireEvent.keyDown(trigger, { key: "ArrowDown" });
    expect(trigger.getAttribute("aria-activedescendant")).toBe(
      screen.getByRole("option", { name: "Alpha" }).id
    );
    fireEvent.keyDown(trigger, { key: "Enter" });

    expect(onChange).toHaveBeenCalledWith("a");
    expect(screen.queryByRole("listbox")).toBeNull();
  });

  it("opens with Space and ArrowDown too", () => {
    const { trigger } = renderSelect();
    fireEvent.keyDown(trigger, { key: " " });
    expect(panel()).toBeTruthy();
    fireEvent.keyDown(trigger, { key: "Escape" });

    fireEvent.keyDown(trigger, { key: "ArrowDown" });
    expect(panel()).toBeTruthy();
  });

  it("lists options under the heading of their group", () => {
    render(
      <Select
        label="Model"
        value="a"
        options={[
          { value: "a", label: "GLM-5.4", group: "OpenCode Go" },
          { value: "b", label: "DS V4", group: "OpenCode Go" },
          { value: "c", label: "Kimi K3", group: "ada / OpenCode" },
        ]}
        onChange={() => undefined}
      />
    );
    fireEvent.click(screen.getByRole("button", { name: "Model" }));
    const list = screen.getByRole("listbox", { name: "Model" });
    const groups = within(list).getAllByRole("group");
    expect(groups.map((group) => group.getAttribute("aria-label"))).toEqual([
      "OpenCode Go",
      "ada / OpenCode",
    ]);
    expect(
      within(groups[0])
        .getAllByRole("option")
        .map((option) => option.textContent)
    ).toEqual(["GLM-5.4", "DS V4"]);
  });

  it("shows a disabled option and refuses to pick it", () => {
    const { onChange, trigger } = renderSelect();
    fireEvent.click(trigger);
    const charlie = within(panel()).getByRole("option", { name: "Charlie" });

    expect(charlie.getAttribute("aria-disabled")).toBe("true");
    fireEvent.click(charlie);

    expect(onChange).not.toHaveBeenCalled();
    expect(screen.getByRole("listbox")).toBeTruthy(); // still open
  });

  it("does not open when disabled", () => {
    render(
      <Select
        label={LABEL}
        value="a"
        options={OPTIONS}
        onChange={vi.fn()}
        disabled
      />
    );
    const trigger = screen.getByRole("button", {
      name: LABEL,
    }) as HTMLButtonElement;
    expect(trigger.disabled).toBe(true);
    fireEvent.click(trigger);
    expect(screen.queryByRole("listbox")).toBeNull();
  });

  it("shows a value that is not in the list as it is", () => {
    renderSelect("zzz");
    expect(screen.getByRole("button", { name: LABEL }).textContent).toContain(
      "zzz"
    );
  });
});

describe("Select font", () => {
  it("marks a code value, and both the trigger and the panel carry the mark", () => {
    render(
      <Select
        label={LABEL}
        value="a"
        options={OPTIONS}
        onChange={vi.fn()}
        mono
      />
    );
    const trigger = screen.getByRole("button", { name: LABEL });
    expect(trigger.classList.contains("select--mono")).toBe(true);

    fireEvent.click(trigger);
    expect(panel().classList.contains("select--mono")).toBe(true);
  });

  it("leaves an ordinary value without the monospace mark", () => {
    render(
      <Select label={LABEL} value="a" options={OPTIONS} onChange={vi.fn()} />
    );
    const trigger = screen.getByRole("button", { name: LABEL });
    expect(trigger.classList.contains("select--mono")).toBe(false);
    fireEvent.click(trigger);
    expect(panel().classList.contains("select--mono")).toBe(false);
  });
});
