// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import InfoTip from "./InfoTip";

afterEach(cleanup);

describe("InfoTip", () => {
  it("lines its bubble up with the right edge of the icon, so it never sticks out of a modal", () => {
    render(<InfoTip label="About the key">The key is kept.</InfoTip>);

    const bubble = screen.getByRole("tooltip", { hidden: true });
    expect(bubble.className).toContain("tip--end");
    expect(bubble.className).not.toContain("tip--start");
  });
});
