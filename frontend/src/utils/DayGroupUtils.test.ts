import { describe, expect, it } from "vitest";
import { dayKind, groupByDay } from "@/utils/DayGroupUtils";

const at = (iso: string) => new Date(iso).toISOString();

describe("groupByDay", () => {
  it("groups items, newest first, by local day", () => {
    const items = [
      { id: 1, date: at("2026-11-18T15:00:00") },
      { id: 2, date: at("2026-11-18T09:00:00") },
      { id: 3, date: at("2026-11-17T20:00:00") },
    ];
    const groups = groupByDay(items, (item) => item.date);
    expect(groups.map((g) => [g.day, g.items.map((i) => i.id)])).toEqual([
      ["2026-11-18", [1, 2]],
      ["2026-11-17", [3]],
    ]);
  });
});

describe("dayKind", () => {
  it("tells today and yesterday from the rest", () => {
    const now = new Date("2026-11-18T12:00:00");
    expect(dayKind("2026-11-18", now)).toBe("today");
    expect(dayKind("2026-11-17", now)).toBe("yesterday");
    expect(dayKind("2026-11-16", now)).toBe("other");
  });
});
