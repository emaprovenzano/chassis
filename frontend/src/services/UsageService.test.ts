import { describe, expect, it } from "vitest";
import type { UsageResponse } from "@/globals/ts/types/ResInterfaces";
import i18n from "@/libs/lang/i18n";
import { buildUsageBlocks } from "./UsageService";

const CLAUDE_GPT: UsageResponse = {
  connections: [
    {
      connection: "agy",
      label: "Antigravity",
      kind: "windows",
      source: "antigravity-quota",
      windows: [
        { name: "other-5h", used_percentage: 0, resets_at: "" },
        { name: "other-week", used_percentage: 0, resets_at: "" },
      ],
      updated_at: null,
    },
  ],
};

describe("the Claude/GPT windows", () => {
  it("have a label in both languages", () => {
    expect(i18n.getResource("it", "settings", "usage.otherFiveHours")).toBe(
      "Claude/GPT 5h"
    );
    expect(i18n.getResource("it", "settings", "usage.otherWeek")).toBe(
      "Claude/GPT settimana"
    );
    expect(i18n.getResource("en", "settings", "usage.otherFiveHours")).toBe(
      "Claude/GPT 5h"
    );
    expect(i18n.getResource("en", "settings", "usage.otherWeek")).toBe(
      "Claude/GPT week"
    );
  });

  it("show their translated labels in the usage block", () => {
    const [block] = buildUsageBlocks(CLAUDE_GPT, [], Date.now());
    const labels = block.rows.map((row) => row.label);

    expect(labels).toContain(i18n.t("settings:usage.otherFiveHours"));
    expect(labels).toContain(i18n.t("settings:usage.otherWeek"));
  });
});
