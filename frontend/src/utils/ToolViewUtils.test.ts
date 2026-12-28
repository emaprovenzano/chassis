import { describe, expect, it } from "vitest";
import type { ToolView } from "@/globals/ts/types/DataInterfaces";
import { isSubagentView, viewKind, viewLabel } from "./ToolViewUtils";

function view(overrides: Partial<ToolView>): ToolView {
  return {
    type: "other",
    label: "",
    summary: "",
    parent_id: null,
    ...overrides,
  };
}

describe("viewLabel", () => {
  it("translates a known type into the tools UI's verb", () => {
    expect(viewLabel(view({ type: "command", label: "Bash" }), "Bash")).toBe(
      "Run"
    );
    expect(viewLabel(view({ type: "read", label: "Read" }), "Read")).toBe(
      "Read"
    );
    expect(viewLabel(view({ type: "think", label: "Agent" }), "Agent")).toBe(
      "Think"
    );
  });

  it("keeps the agent's own name for a subagent and an unknown tool", () => {
    expect(
      viewLabel(view({ type: "subagent", label: "explore" }), "Agent")
    ).toBe("explore");
    expect(viewLabel(view({ type: "other", label: "run_sql" }), null)).toBe(
      "run_sql"
    );
  });

  it("falls back to the call's name, then to Tool, for a log without a view", () => {
    expect(viewLabel(null, "Bash")).toBe("Bash");
    expect(viewLabel(null, null)).toBe("Tool");
  });
});

describe("viewKind", () => {
  it("maps a view type to the card's kind", () => {
    expect(viewKind(view({ type: "command" }))).toBe("execute");
    expect(viewKind(view({ type: "subagent" }))).toBe("think");
    expect(viewKind(null)).toBeNull();
  });

  it("knows a subagent", () => {
    expect(isSubagentView(view({ type: "subagent" }))).toBe(true);
    expect(isSubagentView(view({ type: "command" }))).toBe(false);
    expect(isSubagentView(null)).toBe(false);
  });
});
