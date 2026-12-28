// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import Disclosure from "./Disclosure";

afterEach(cleanup);

describe("Disclosure", () => {
  it("renders its summary with the class the focus rules target", () => {
    const { container } = render(
      <Disclosure summary="Details" className="event-notice__details">
        <pre>raw text</pre>
      </Disclosure>
    );

    const summary = container.querySelector("summary");
    expect(summary?.classList.contains("disclosure__summary")).toBe(true);
    expect(summary?.textContent).toBe("Details");
    expect(screen.getByText("raw text")).toBeTruthy();
  });
});
