import { describe, expect, it } from "vitest";
import { defaultEffort } from "./SessionsService";

describe("defaultEffort", () => {
  it("is the lowest effort on offer", () => {
    expect(defaultEffort(["medium", "high", "low", "default"])).toBe("low");
    expect(defaultEffort(["high", "medium", "max"])).toBe("medium");
    expect(defaultEffort(["xhigh", "max"])).toBe("xhigh");
  });

  it("falls back to the first value when none is a known level", () => {
    expect(defaultEffort(["default"])).toBe("default");
    expect(defaultEffort([])).toBe("default");
  });

  it("uses the effort the user set for the provider when the model offers it", () => {
    expect(defaultEffort(["low", "high"], "high")).toBe("high");
    expect(defaultEffort(["low", "high"], "max")).toBe("low");
  });
});
