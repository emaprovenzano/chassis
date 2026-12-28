import { describe, expect, it } from "vitest";
import { placeMenu } from "./PlaceMenuUtils";

const viewport = { width: 1920, height: 1080 };
const size = { width: 200, height: 120 };

describe("placeMenu", () => {
  it("opens below the trigger when there is room", () => {
    const placed = placeMenu(
      { left: 100, top: 100, right: 160, bottom: 130 },
      size,
      viewport
    );
    expect(placed).toMatchObject({
      left: 100,
      top: 134,
      flippedX: false,
      flippedY: false,
    });
  });

  it("flips above when the trigger is at the bottom", () => {
    const placed = placeMenu(
      { left: 100, top: 1000, right: 160, bottom: 1040 },
      size,
      viewport
    );
    expect(placed.flippedY).toBe(true);
    expect(placed.top + size.height).toBeLessThanOrEqual(1000);
  });

  it("flips left when the trigger is at the right edge", () => {
    const placed = placeMenu(
      { left: 1800, top: 100, right: 1860, bottom: 130 },
      size,
      viewport
    );
    expect(placed.flippedX).toBe(true);
    expect(placed.left + size.width).toBeLessThanOrEqual(viewport.width - 8);
  });

  it("clamps inside the viewport and says how tall it may be", () => {
    const tall = { width: 200, height: 900 };
    const placed = placeMenu(
      { left: 10, top: 100, right: 70, bottom: 130 },
      tall,
      viewport
    );
    expect(placed.top).toBeGreaterThanOrEqual(8);
    expect(placed.top + placed.maxHeight).toBeLessThanOrEqual(
      viewport.height - 8
    );
  });

  it("keeps the menu on screen on a phone", () => {
    const phone = { width: 390, height: 844 };
    const placed = placeMenu(
      { left: 300, top: 700, right: 360, bottom: 740 },
      { width: 240, height: 200 },
      phone
    );
    expect(placed.left).toBeGreaterThanOrEqual(8);
    expect(placed.left + 240).toBeLessThanOrEqual(phone.width - 8);
    expect(placed.top).toBeGreaterThanOrEqual(8);
    expect(placed.top + Math.min(200, placed.maxHeight)).toBeLessThanOrEqual(
      phone.height - 8
    );
  });
});
