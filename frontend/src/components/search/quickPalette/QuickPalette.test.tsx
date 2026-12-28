// @vitest-environment jsdom
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import QuickPalette from "./QuickPalette";
import type { PaletteSource } from "@/utils/PaletteUtils";
import { makeRun } from "@/testing/runs";

function run(
  overrides: Partial<RunSummary> & Pick<RunSummary, "run_id">
): RunSummary {
  return makeRun({
    task: "S-00001",
    kind: "worker",
    connection: "deepseek",
    model: "deepseek-v4-flash",
    cwd: "/workspace",
    status: "done",
    started_at: "2026-10-20T10:00:00Z",
    repo: null,
    branch: null,
    pid: null,
    ended_at: null,
    parent: null,
    effective_status: "done",
    elapsed_s: 10,
    now: null,
    cost_usd: null,
    num_turns: null,
    ...overrides,
  });
}

const RUNS = [
  run({ run_id: "W-1", task: "S-00004a", now: "Bash: uv run pytest -q" }),
  run({ run_id: "W-2", task: "S-00005 cleanup", effective_status: "error" }),
];

const settle = () => act(() => vi.runOnlyPendingTimersAsync());

function renderPalette(
  overrides: {
    runs?: RunSummary[];
    extraSources?: PaletteSource[];
    onOpenRun?: (runId: string) => void;
    onClose?: () => void;
  } = {}
) {
  const onOpenRun = overrides.onOpenRun ?? vi.fn();
  const onClose = overrides.onClose ?? vi.fn();
  render(
    <QuickPalette
      runs={overrides.runs ?? RUNS}
      extraSources={overrides.extraSources}
      onOpenRun={onOpenRun}
      onClose={onClose}
    />
  );
  return { onOpenRun, onClose, input: screen.getByRole("combobox") };
}

afterEach(() => {
  cleanup();
  window.localStorage.clear();
});

describe("QuickPalette", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    return () => {
      vi.useRealTimers();
    };
  });

  it("filters runs by task id and opens the result with Enter", async () => {
    const { onOpenRun, onClose, input } = renderPalette();

    fireEvent.change(input, { target: { value: "S-00004a" } });
    await settle();
    const options = screen.getAllByRole("option");
    expect(options).toHaveLength(1);
    expect(options[0].textContent).toContain("S-00004a");

    fireEvent.keyDown(input, { key: "Enter" });
    expect(onOpenRun).toHaveBeenCalledWith("W-1");
    expect(onClose).toHaveBeenCalled();
  });

  it("navigates with arrow keys before opening", async () => {
    const { onOpenRun, input } = renderPalette();

    fireEvent.change(input, { target: { value: "S-0" } });
    await settle();
    fireEvent.keyDown(input, { key: "ArrowDown" });
    expect(screen.getAllByRole("option")[1].getAttribute("aria-selected")).toBe(
      "true"
    );

    fireEvent.keyDown(input, { key: "Enter" });
    expect(onOpenRun).toHaveBeenCalledWith("W-2");
  });

  it("closes on Escape and shows the empty state for no matches", async () => {
    const onClose = vi.fn();
    const { input } = renderPalette({ onClose });

    fireEvent.change(input, { target: { value: "nothing-matches-this" } });
    await settle();
    expect(screen.getByText("No matches")).toBeTruthy();

    fireEvent.keyDown(input, { key: "Escape" });
    expect(onClose).toHaveBeenCalled();
  });

  it("renders extra sources in their own group", async () => {
    const openFile = vi.fn();
    const files: PaletteSource = {
      id: "files",
      label: "Files",
      items: [
        {
          id: "f-1",
          title: "demo-api/main.py",
          searchText: "demo-api/main.py",
          onOpen: openFile,
        },
      ],
    };
    const { input } = renderPalette({ extraSources: [files] });

    fireEvent.change(input, { target: { value: "main" } });
    await settle();
    expect(screen.getByText("Files")).toBeTruthy();
    fireEvent.click(screen.getByRole("option", { name: /main\.py/ }));
    expect(openFile).toHaveBeenCalled();
  });
});

describe("QuickPalette recents and debounce", () => {
  const FILES: PaletteSource = {
    id: "files",
    label: "Files",
    items: ["a.py", "b.py", "c.py", "d.py"].map((name) => ({
      id: name,
      title: name,
      recentKey: `file:${name}`,
      searchText: name,
    })),
  };
  const MANY_RUNS = ["W-1", "W-2", "W-3", "W-4"].map((id) =>
    run({ run_id: id, task: `T-${id}` })
  );

  it("shows nothing but the input when there are no recents", () => {
    renderPalette();
    expect(screen.queryAllByRole("option")).toHaveLength(0);
    expect(screen.queryByText("No matches")).toBeNull();
  });

  it("shows at most 3 recent runs and 3 recent files for an empty query", () => {
    window.localStorage.setItem(
      "chassis.recents",
      JSON.stringify([
        "run:W-4",
        "file:d.py",
        "run:W-3",
        "file:c.py",
        "run:W-2",
        "file:b.py",
        "run:W-1",
        "file:a.py",
      ])
    );
    renderPalette({ runs: MANY_RUNS, extraSources: [FILES] });

    const titles = screen
      .getAllByRole("option")
      .map((option) => option.textContent);
    expect(titles).toHaveLength(6);
    expect(titles[0]).toContain("T-W-4");
    expect(titles[2]).toContain("T-W-2");
    expect(titles.some((text) => text?.includes("T-W-1"))).toBe(false);
    expect(titles[3]).toContain("d.py");
    expect(titles.some((text) => text?.includes("a.py"))).toBe(false);
  });

  it("survives unreadable storage", () => {
    window.localStorage.setItem("chassis.recents", "{not json");
    renderPalette();
    expect(screen.queryAllByRole("option")).toHaveLength(0);
  });

  it("debounces typing by 150 ms and caps each group at 5", async () => {
    vi.useFakeTimers();
    try {
      const many = Array.from({ length: 8 }, (_, index) =>
        run({ run_id: `W-${index}`, task: `job-${index}` })
      );
      const { input } = renderPalette({ runs: many });

      fireEvent.change(input, { target: { value: "job" } });
      await act(() => vi.advanceTimersByTimeAsync(149));
      expect(screen.queryAllByRole("option")).toHaveLength(0);

      await act(() => vi.advanceTimersByTimeAsync(2));
      expect(screen.getAllByRole("option")).toHaveLength(5);
    } finally {
      vi.useRealTimers();
    }
  });
});
