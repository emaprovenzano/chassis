import { describe, expect, it } from "vitest";
import { cheapestModel, lowestEffort } from "./ExtractionModelUtils";

describe("cheapestModel", () => {
  it("takes the first cheap-looking name, else the first model", () => {
    expect(cheapestModel(["opus", "sonnet", "haiku"])).toBe("haiku");
    expect(cheapestModel(["big", "x-mini"])).toBe("x-mini");
    expect(cheapestModel(["big", "huge"])).toBe("big");
    expect(cheapestModel([])).toBe("");
  });

  it("picks Haiku 5.5 from Claude's fourteen ids in the agent's order", () => {
    const claude = [
      "default",
      "opus",
      "sonnet",
      "fable",
      "haiku",
      "claude-fable-5-1",
      "claude-haiku-4-5-20251001",
      "claude-sonnet-5",
      "claude-opus-5",
      "claude-fable-5",
      "claude-opus-4-8",
      "claude-opus-4-7",
      "claude-opus-4-6",
      "claude-sonnet-4-6",
    ];
    expect(cheapestModel(claude)).toBe("haiku");
  });
});

describe("lowestEffort", () => {
  it("is the lowest known level, never default, and null without any", () => {
    expect(lowestEffort(["high", "low", "medium", "default"])).toBe("low");
    expect(lowestEffort(["default"])).toBeNull();
    expect(lowestEffort(["fast", "slow"])).toBe("fast");
    expect(lowestEffort(undefined)).toBeNull();
  });
});
