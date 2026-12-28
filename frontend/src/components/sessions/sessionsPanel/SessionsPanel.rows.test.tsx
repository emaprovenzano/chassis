// @vitest-environment jsdom
import { cleanup, screen } from "@testing-library/react";
import { render } from "@/testing/render";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import css from "@/components/ui/listRow/ListRow.scss?inline";
import SessionsPanel from "./SessionsPanel";
import { makeRun } from "@/testing/runs";

const WORKER: RunSummary = makeRun({
  run_id: "W-1",
  task: "S-00001",
  kind: "worker",
  tier: "orchestrator",
  connection: "deepseek",
  model: "deepseek-v4-flash",
  cwd: "/workspace",
  status: "running",
  started_at: "2026-10-20T10:00:00Z",
  repo: null,
  branch: null,
  pid: null,
  ended_at: null,
  parent: null,
  effective_status: "running",
  elapsed_s: 10,
  now: null,
  cost_usd: null,
  num_turns: null,
});

function row(): HTMLElement {
  return document.querySelector(".list-row") as HTMLElement;
}

function renderPanel(selectedId: string | null) {
  return render(
    <SessionsPanel
      runs={[WORKER]}
      loading={false}
      fetchedAt={Date.now()}
      selectedId={selectedId}
      onSelectRun={vi.fn()}
      error={null}
      connections={[]}
      connectionsLoading={false}
      connectionsError={null}
      onSessionCreated={vi.fn()}
    />
  );
}

afterEach(() => {
  cleanup();
});

describe("empty panel", () => {
  it("shows Lead · 0 and no empty text when there are no runs and not loading", () => {
    render(
      <SessionsPanel
        runs={[]}
        loading={false}
        fetchedAt={Date.now()}
        selectedId={null}
        onSelectRun={vi.fn()}
        error={null}
        connections={[]}
        connectionsLoading={false}
        connectionsError={null}
        onSessionCreated={vi.fn()}
      />
    );

    expect(screen.getByText("Lead · 0")).toBeTruthy();
    expect(screen.queryByText(/No sessions yet/)).toBeNull();
  });
});

describe("selected session row", () => {
  it("only toggles the sel class: no inline styles, same structure", () => {
    renderPanel("W-1");
    const selected = row();
    expect(selected.getAttribute("style")).toBeNull();
    expect(selected.className.split(" ")).toContain("sel");
    const normalClasses = selected.className
      .split(" ")
      .filter((name) => name !== "sel");
    cleanup();

    renderPanel(null);
    const normal = row();
    expect(normal.getAttribute("style")).toBeNull();
    expect(normal.className.split(" ")).toEqual(normalClasses);
  });

  it("has no bare .sel rule in the sessions styles and .list-row.sel only changes colour", () => {
    expect(css).not.toMatch(/^\.sel\s*[{,]/m);
    const rule = css.match(/\.list-row\.sel\s*\{([^}]*)\}/)?.[1] ?? "";
    const properties = rule
      .split(";")
      .map((line) => line.split(":")[0].trim())
      .filter(Boolean);
    expect(properties.sort()).toEqual(["background", "border-color"]);
  });
});
