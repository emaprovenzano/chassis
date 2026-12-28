// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import "@/libs/lang/i18n";
import { afterEach, describe, expect, it } from "vitest";
import GateCard from "./GateCard";
import type { GateResult } from "@/globals/ts/types/DataInterfaces";

function gate(overrides: Partial<GateResult> = {}): GateResult {
  return {
    ok: false,
    number: 1,
    summary: "checkpoint",
    commands: [],
    duration_ms: 0,
    ...overrides,
  };
}

afterEach(() => {
  cleanup();
});

describe("GateCard", () => {
  it("says a restricted project's checks did not run", () => {
    const { container } = render(
      <GateCard gate={gate({ refused: "restricted" })} />
    );

    expect(
      screen.getByText("Not run: this project is in restricted mode.")
    ).toBeTruthy();
    expect(container.querySelector(".tcard")?.getAttribute("data-result")).toBe(
      "fail"
    );
    expect(container.querySelector(".gate-row")).toBeNull();
  });

  it("says the checks changed since they were accepted", () => {
    render(<GateCard gate={gate({ refused: "not_accepted" })} />);

    expect(
      screen.getByText(
        "Not run: the checks changed since you accepted them (Settings › Checks)."
      )
    ).toBeTruthy();
  });
});
