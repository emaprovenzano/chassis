import { describe, expect, it } from "vitest";
import { computeLineDiff, diffStats } from "./LineDiffUtils";

describe("computeLineDiff", () => {
  it("numbers context, removed and added lines from the fragments", () => {
    const hunks = computeLineDiff(
      "alpha\nbeta\ngamma\n",
      "alpha\nBETA\ngamma\n"
    );

    expect(hunks).toHaveLength(1);
    expect(hunks[0].header).toBe("@@ -1,3 +1,3 @@");
    expect(hunks[0].rows).toEqual([
      { kind: "context", oldLine: 1, newLine: 1, sign: "", text: "alpha" },
      { kind: "del", oldLine: 2, newLine: null, sign: "-", text: "beta" },
      { kind: "add", oldLine: null, newLine: 2, sign: "+", text: "BETA" },
      { kind: "context", oldLine: 3, newLine: 3, sign: "", text: "gamma" },
    ]);
  });

  it("treats a Write as pure additions starting at line 1", () => {
    const hunks = computeLineDiff("", "one\ntwo");

    expect(hunks).toHaveLength(1);
    expect(
      hunks[0].rows.map((row) => [row.kind, row.oldLine, row.newLine])
    ).toEqual([
      ["add", null, 1],
      ["add", null, 2],
    ]);
  });

  it("keeps line numbers aligned across separate hunks", () => {
    const oldText = "a\nb\nc\nd\ne\nf\ng\nh\ni\nj\n";
    const newText = "a\nb\nc\nd\nE\nf\ng\nh\ni\nJ\n";
    const hunks = computeLineDiff(oldText, newText, 1);

    expect(hunks).toHaveLength(2);
    expect(hunks[1].rows.at(-1)).toMatchObject({
      kind: "add",
      newLine: 10,
      text: "J",
    });
  });

  it("returns no hunks when the fragments are equal", () => {
    expect(computeLineDiff("same", "same")).toEqual([]);
  });
});

describe("diffStats", () => {
  it("counts additions and removals", () => {
    expect(diffStats("a\nb\nc", "a\nB\nc\nd")).toEqual({
      added: 2,
      removed: 1,
    });
  });
});
