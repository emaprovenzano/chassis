// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import Tooltip from "./Tooltip";

afterEach(cleanup);

describe("Tooltip", () => {
  it("describes the control and closes on press until the pointer leaves", () => {
    const { container } = render(
      <Tooltip content="Usage">
        <button>open</button>
      </Tooltip>
    );
    const wrap = container.querySelector(".tip-wrap")!;
    const button = screen.getByRole("button");
    expect(button.getAttribute("aria-describedby")).toBe(
      screen.getByRole("tooltip").id
    );
    expect(wrap.hasAttribute("data-pressed")).toBe(false);
    fireEvent.pointerDown(button);
    expect(wrap.hasAttribute("data-pressed")).toBe(true);
    fireEvent.pointerLeave(wrap);
    expect(wrap.hasAttribute("data-pressed")).toBe(false);
  });
});
