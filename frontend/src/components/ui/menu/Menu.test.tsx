// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import Menu, { MenuItem } from "@/components/ui/menu/Menu";

const anchor = { left: 300, top: 700, right: 360, bottom: 740 };

describe("Menu on a phone", () => {
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("is placed by the anchor inside a 390px viewport, not as a bottom sheet", () => {
    vi.stubGlobal("innerWidth", 390);
    vi.stubGlobal("innerHeight", 844);
    render(
      <Menu anchor={anchor} label="Session" onClose={() => undefined}>
        <MenuItem onClick={() => undefined}>Rename</MenuItem>
      </Menu>
    );
    const panel = screen.getByRole("menu");
    expect(panel.style.position).toBe("fixed");
    expect(panel.style.top).not.toBe("");
    expect(panel.style.bottom).toBe("");
    expect(Number.parseFloat(panel.style.left)).toBeGreaterThanOrEqual(8);
  });

  it("closes on a tap outside and stays open on a tap inside", () => {
    const onClose = vi.fn();
    render(
      <Menu anchor={anchor} label="Session" onClose={onClose}>
        <MenuItem onClick={() => undefined}>Rename</MenuItem>
      </Menu>
    );
    fireEvent.mouseDown(screen.getByText("Rename"));
    expect(onClose).not.toHaveBeenCalled();
    fireEvent.mouseDown(document.body);
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});

describe("Menu height", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("never clamps a short menu below its own height, border included (no scrollbar)", () => {
    // Opening, the panel is scaled by its animation: its bounding box is smaller than it is. The
    // layout sizes are the real ones: 72 of content and padding, 2 of border.
    const layout = HTMLElement.prototype;
    vi.spyOn(layout, "scrollHeight", "get").mockReturnValue(72);
    vi.spyOn(layout, "clientHeight", "get").mockReturnValue(72);
    vi.spyOn(layout, "offsetHeight", "get").mockReturnValue(74);
    vi.spyOn(layout, "offsetWidth", "get").mockReturnValue(200);
    vi.spyOn(layout, "getBoundingClientRect").mockReturnValue({
      width: 194,
      height: 71.8,
    } as DOMRect);
    render(
      <Menu anchor={anchor} label="Project" onClose={() => undefined}>
        <MenuItem onClick={() => undefined}>Open in a new window</MenuItem>
        <MenuItem danger onClick={() => undefined}>
          Remove from chassis…
        </MenuItem>
      </Menu>
    );
    const panel = screen.getByRole("menu");
    expect(Number.parseFloat(panel.style.maxHeight)).toBeGreaterThanOrEqual(74);
  });
});
