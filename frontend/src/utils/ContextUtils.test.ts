import { describe, expect, it } from "vitest";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import { contextTone, contextUsage, formatTokens } from "./ContextUtils";

function summary(
  tokens: number | null | undefined,
  window: number | null | undefined
) {
  return { context_tokens: tokens, context_window: window } as RunSummary;
}

describe("context meter", () => {
  it("formats tokens as k and M", () => {
    expect(formatTokens(950)).toBe("950");
    expect(formatTokens(48_000)).toBe("48k");
    expect(formatTokens(1500)).toBe("1.5k");
    expect(formatTokens(200_000)).toBe("200k");
    expect(formatTokens(1_000_000)).toBe("1M");
    expect(formatTokens(1_250_000)).toBe("1.3M");
  });

  it("warns from 70% and flags danger from 90%", () => {
    expect(contextTone(69.9)).toBe("accent");
    expect(contextTone(70)).toBe("warn");
    expect(contextTone(89.9)).toBe("warn");
    expect(contextTone(90)).toBe("danger");
  });

  it("builds the label and hides when unknown", () => {
    expect(contextUsage(summary(48_000, 200_000))).toMatchObject({
      label: "ctx 48k / 200k · 24%",
      tone: "accent",
      pct: 24,
    });
    expect(contextUsage(summary(408_000, 1_000_000))?.label).toBe(
      "ctx 408k / 1M · 41%"
    );
    expect(contextUsage(summary(190_000, 200_000))?.tone).toBe("danger");
    expect(contextUsage(summary(null, 200_000))).toBeNull();
    expect(contextUsage(summary(undefined, undefined))).toBeNull();
    expect(contextUsage(summary(10, 0))).toBeNull();
  });
});
