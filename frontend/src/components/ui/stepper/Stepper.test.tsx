// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import Stepper from "./Stepper";

afterEach(cleanup);

function renderStepper(value: number, onChange = vi.fn()) {
  render(
    <Stepper
      value={value}
      onChange={onChange}
      min={1}
      max={3}
      label="Count"
      decreaseLabel="Fewer"
      increaseLabel="More"
    />
  );
  return onChange;
}

describe("Stepper", () => {
  it("steps by one with the buttons and takes typing", () => {
    const onChange = renderStepper(2);
    fireEvent.click(screen.getByRole("button", { name: "More" }));
    expect(onChange).toHaveBeenLastCalledWith(3);
    fireEvent.click(screen.getByRole("button", { name: "Fewer" }));
    expect(onChange).toHaveBeenLastCalledWith(1);
    fireEvent.change(screen.getByLabelText("Count"), {
      target: { value: "7" },
    });
    expect(onChange).toHaveBeenLastCalledWith(7);
  });

  it("stops at the limits", () => {
    renderStepper(1);
    expect(
      (screen.getByRole("button", { name: "Fewer" }) as HTMLButtonElement)
        .disabled
    ).toBe(true);
    cleanup();
    renderStepper(3);
    expect(
      (screen.getByRole("button", { name: "More" }) as HTMLButtonElement)
        .disabled
    ).toBe(true);
  });
});
