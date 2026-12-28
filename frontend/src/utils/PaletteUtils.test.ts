import { describe, expect, it } from "vitest";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import { scoreItem, searchSources, type PaletteSource } from "./PaletteUtils";
import { buildRunSource } from "@/services/SearchPaletteService";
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

const RUNS: RunSummary[] = [
  run({
    run_id: "W-1",
    task: "S-00004a",
    now: "Bash: uv run pytest -q",
    effective_status: "running",
  }),
  run({
    run_id: "S-1",
    kind: "session",
    task: "S-00003",
    title: "Prompt templates",
    connection: "claude-pro",
    model: "opus",
    status: "idle",
    effective_status: "idle",
  }),
];

describe("palette matching", () => {
  it("finds a run by task id", () => {
    const groups = searchSources([buildRunSource(RUNS)], "S-00004a");
    expect(groups).toHaveLength(1);
    expect(groups[0].source.label).toBe("Runs");
    expect(groups[0].items.map((item) => item.runId)).toEqual(["W-1"]);
  });

  it("matches title, model, provider and now", () => {
    const source = buildRunSource(RUNS);
    const ids = (query: string) =>
      searchSources([source], query)[0]?.items.map((item) => item.runId) ?? [];

    expect(ids("prompt")).toEqual(["S-1"]);
    expect(ids("opus")).toEqual(["S-1"]);
    expect(ids("deepseek")).toEqual(["W-1"]);
    expect(ids("pytest")).toEqual(["W-1"]);
  });

  it("supports simple fuzzy subsequence matching", () => {
    const item = buildRunSource(RUNS).items[0];
    expect(scoreItem(item, "s4a")).not.toBeNull();
    expect(scoreItem(item, "zzz")).toBeNull();
  });

  it("keeps extra sources as separate groups for later tabs", () => {
    const files: PaletteSource = {
      id: "files",
      label: "Files",
      items: [
        {
          id: "f-1",
          title: "demo-api/main.py",
          searchText: "demo-api/main.py",
        },
      ],
    };

    const groups = searchSources([buildRunSource(RUNS), files], "main");
    expect(groups.map((group) => group.source.label)).toEqual(["Files"]);
    expect(groups[0].items[0].title).toBe("demo-api/main.py");
  });

  it("drops empty groups and ranks exact matches first", () => {
    const groups = searchSources([buildRunSource(RUNS)], "s-003");
    expect(groups).toHaveLength(1);
    expect(groups[0].items[0].runId).toBe("S-1");
  });
});
