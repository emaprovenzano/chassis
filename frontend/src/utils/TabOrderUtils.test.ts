import { expect, it } from "vitest";
import { finalIndex, insertionIndex, moveItem } from "./TabOrderUtils";

it("moves an item and leaves the list alone when nothing changes", () => {
  expect(moveItem(["a", "b", "c"], 0, 2)).toEqual(["b", "c", "a"]);
  expect(moveItem(["a", "b", "c"], 2, 0)).toEqual(["c", "a", "b"]);
  expect(moveItem(["a", "b", "c"], 1, 1)).toEqual(["a", "b", "c"]);
  expect(moveItem(["a", "b", "c"], 1, 5)).toEqual(["a", "b", "c"]);
});

it("finds the insertion point from the centres the pointer passed", () => {
  const centres = [50, 150, 250];
  expect(insertionIndex(centres, 10)).toBe(0);
  expect(insertionIndex(centres, 160)).toBe(2);
  expect(insertionIndex(centres, 400)).toBe(3);
});

it("turns an insertion index into the dragged tab’s final index", () => {
  expect(finalIndex(0, 0)).toBe(0);
  expect(finalIndex(0, 3)).toBe(2);
  expect(finalIndex(2, 0)).toBe(0);
  expect(finalIndex(1, 2)).toBe(1);
});
