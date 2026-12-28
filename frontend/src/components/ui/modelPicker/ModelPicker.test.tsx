// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import ModelPicker from "./ModelPicker";

afterEach(cleanup);

const MODELS = ["alpha-1", "alpha-2", "beta-1", "gamma-1"];

function renderPicker(selected: string[] = [], models = MODELS) {
  const onChange = vi.fn();
  render(
    <ModelPicker
      models={models}
      selected={selected}
      onChange={onChange}
      label="Models"
    />
  );
  return { onChange };
}

function checkbox(name: string): HTMLInputElement {
  return screen.getByRole("checkbox", { name }) as HTMLInputElement;
}

/**
 * one checkbox per model, a search field only when the list is long, "select all" and
 * "none" acting on the rows shown, and a counter of the whole selection.
 */
describe("ModelPicker", () => {
  it("shows a Claude list of fourteen models whole, flat, in the agent's own order", () => {
    const claude: Array<[string, string]> = [
      ["default", "Default (recommended)"],
      ["opus", "Opus 5.5"],
      ["sonnet", "Sonnet 5.5"],
      ["fable", "Fable 5.2"],
      ["haiku", "Haiku 5.5"],
      ["claude-fable-5-1", "Fable 5.1"],
      ["claude-haiku-4-5-20251001", "Haiku 4.5"],
      ["claude-sonnet-5", "Sonnet 5"],
      ["claude-opus-5", "Opus 5"],
      ["claude-fable-5", "Fable 5"],
      ["claude-opus-4-8", "Opus 4.8"],
      ["claude-opus-4-7", "Opus 4.7"],
      ["claude-opus-4-6", "Opus 4.6"],
      ["claude-sonnet-4-6", "Sonnet 4.6"],
    ];
    render(
      <ModelPicker
        models={claude.map(([id]) => id)}
        labels={Object.fromEntries(claude)}
        selected={[]}
        onChange={vi.fn()}
        label="Models"
      />
    );

    const boxes = screen.getAllByRole("checkbox");
    expect(boxes).toHaveLength(14);
    expect(
      boxes.map((box) => box.closest("label")?.textContent?.trim())
    ).toEqual(claude.map(([, label]) => label));
    expect(screen.getByLabelText("Search models")).toBeTruthy(); // the list scrolls and searches
  });

  it("lists a checked model the provider no longer reports as not available, removable", () => {
    const { onChange } = renderPicker(["opus", "alpha-1"]);

    expect(screen.getByText("Not available")).toBeTruthy();
    const old = screen.getByRole("checkbox", {
      name: /opus/,
    }) as HTMLInputElement;
    expect(old.checked).toBe(true);
    fireEvent.click(old);
    expect(onChange).toHaveBeenLastCalledWith(["alpha-1"]);
  });

  it("names a model by its label when the provider gives one, else by its id without the provider prefix", () => {
    render(
      <ModelPicker
        models={["claude-opus-5-5", "opencode-go/kimi-k3"]}
        labels={{ "claude-opus-5-5": "Opus 5.5" }}
        selected={[]}
        onChange={vi.fn()}
        label="Models"
      />
    );

    expect(checkbox("Opus 5.5")).toBeTruthy();
    expect(checkbox("kimi-k3")).toBeTruthy();
  });

  it("shows one checkbox per model and the checked ones ticked", () => {
    renderPicker(["alpha-2"]);
    expect(screen.getAllByRole("checkbox")).toHaveLength(4);
    expect(checkbox("alpha-2").checked).toBe(true);
    expect(checkbox("alpha-1").checked).toBe(false);
    expect(screen.getByText("1 selected")).toBeTruthy();
  });

  it("checks and unchecks a single model", () => {
    const { onChange } = renderPicker(["alpha-1"]);
    fireEvent.click(checkbox("beta-1"));
    expect(onChange).toHaveBeenLastCalledWith(["alpha-1", "beta-1"]);

    fireEvent.click(checkbox("alpha-1"));
    expect(onChange).toHaveBeenLastCalledWith([]);
  });

  it("files the models under their agent's sections", () => {
    render(
      <ModelPicker
        models={["opencode-go/glm-5.4", "opencode-go/ds", "opencode/kimi-k3"]}
        selected={[]}
        onChange={vi.fn()}
        sections={{
          "opencode-go/glm-5.4": "OpenCode Go",
          "opencode-go/ds": "OpenCode Go",
          "opencode/kimi-k3": "ada / OpenCode",
        }}
        label="Models"
      />
    );

    const headings = screen
      .getAllByRole("presentation")
      .map((row) => row.textContent);
    expect(headings).toEqual(["OpenCode Go", "ada / OpenCode"]);
  });

  it("keeps one heading per section when the list interleaves them, in the agent's order", () => {
    render(
      <ModelPicker
        models={["one-a", "two-a", "one-b"]}
        selected={[]}
        onChange={vi.fn()}
        sections={{ "one-a": "One", "two-a": "Two", "one-b": "One" }}
        label="Models"
      />
    );

    const headings = screen
      .getAllByRole("presentation")
      .map((row) => row.textContent);
    expect(headings).toEqual(["One", "Two"]);
    expect(
      screen
        .getAllByRole("checkbox")
        .map((box) => box.closest("label")?.textContent?.trim())
    ).toEqual(["one-a", "one-b", "two-a"]);
  });

  it("is one dropdown with the same sections for a single model", () => {
    const onChange = vi.fn();
    render(
      <ModelPicker
        variant="single"
        label="Model"
        value="a"
        onChange={onChange}
        options={[
          { value: "a", label: "Alpha", group: "One" },
          { value: "b", label: "Beta", group: "One" },
          { value: "c", label: "Gamma", group: "Two" },
        ]}
      />
    );

    fireEvent.click(screen.getByRole("button", { name: "Model" }));
    const panel = screen.getByRole("listbox", { name: "Model" });
    expect(
      within(panel)
        .getAllByRole("option")
        .map((option) => option.textContent)
    ).toEqual(["Alpha", "Beta", "Gamma"]);
    fireEvent.click(within(panel).getByRole("option", { name: "Gamma" }));
    expect(onChange).toHaveBeenCalledWith("c");
  });

  it("shows the search field only above ten models", () => {
    renderPicker([], MODELS);
    expect(screen.queryByLabelText("Search models")).toBeNull();

    cleanup();
    const many = Array.from({ length: 11 }, (_, index) => `model-${index}`);
    renderPicker([], many);
    expect(screen.getByLabelText("Search models")).toBeTruthy();
  });

  it("filters the list and keeps the counter on the whole selection", () => {
    const many = [
      ...MODELS,
      ...Array.from({ length: 8 }, (_, index) => `other-${index}`),
    ];
    renderPicker(["gamma-1"], many);

    fireEvent.change(screen.getByLabelText("Search models"), {
      target: { value: "ALPHA" },
    });
    expect(screen.getAllByRole("checkbox")).toHaveLength(2);
    expect(screen.getByText("1 selected")).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Search models"), {
      target: { value: "nothing" },
    });
    expect(screen.queryAllByRole("checkbox")).toHaveLength(0);
    expect(screen.getByText("No model matches the search.")).toBeTruthy();
  });

  it("selects and clears only the rows the filter shows", () => {
    const many = [
      ...MODELS,
      ...Array.from({ length: 8 }, (_, index) => `other-${index}`),
    ];
    const { onChange } = renderPicker(["gamma-1"], many);

    fireEvent.change(screen.getByLabelText("Search models"), {
      target: { value: "alpha" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Select all" }));
    expect(onChange).toHaveBeenLastCalledWith([
      "gamma-1",
      "alpha-1",
      "alpha-2",
    ]);

    fireEvent.click(screen.getByRole("button", { name: "None" }));
    expect(onChange).toHaveBeenLastCalledWith(["gamma-1"]);
  });

  it("says so when the provider offers nothing", () => {
    renderPicker([], []);
    expect(screen.queryAllByRole("checkbox")).toHaveLength(0);
    expect(screen.getByText("This connection lists no models.")).toBeTruthy();
    expect(
      (screen.getByRole("button", { name: "Select all" }) as HTMLButtonElement)
        .disabled
    ).toBe(true);
  });

  it("lists the models checked at the start first, and keeps the order while ticking", () => {
    const { onChange } = renderPicker(["gamma-1"]);

    const names = () =>
      screen
        .getAllByRole("checkbox")
        .map(
          (box) =>
            box.getAttribute("aria-label") ?? box.closest("label")?.textContent
        );
    expect(names()[0]).toBe("gamma-1");
    expect(names()).toEqual(["gamma-1", "alpha-1", "alpha-2", "beta-1"]);

    fireEvent.click(checkbox("beta-1"));
    expect(onChange).toHaveBeenCalled();
    expect(names()).toEqual(["gamma-1", "alpha-1", "alpha-2", "beta-1"]);
  });
});
