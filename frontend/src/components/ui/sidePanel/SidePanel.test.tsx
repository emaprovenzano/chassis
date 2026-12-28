// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import SidePanel from "./SidePanel";

afterEach(cleanup);

describe("SidePanel", () => {
  it("shows a title, a toolbar and its body, and closes on the button or Esc", () => {
    const onClose = vi.fn();
    render(
      <SidePanel title="Explore" toolbar={<span>done</span>} onClose={onClose}>
        <p>the body</p>
      </SidePanel>
    );

    const panel = screen.getByRole("dialog", { name: "Explore" });
    expect(panel.textContent).toContain("done");
    expect(panel.textContent).toContain("the body");

    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(2);
  });
});
