// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import "@/libs/lang/i18n";
import { afterEach, describe, expect, it, vi } from "vitest";
import TrustStep from "./TrustStep";

afterEach(cleanup);

describe("TrustStep", () => {
  it("lists the files and checks a person would trust", () => {
    render(
      <TrustStep
        items={[
          { kind: "file", path: ".mcp.json" },
          { kind: "check", repo: ".", cmd: "pytest" },
        ]}
        onChoose={vi.fn()}
      />
    );

    expect(
      screen.getByText("Do you trust the authors of this folder?")
    ).toBeTruthy();
    expect(screen.getByText(/workers act on their own/)).toBeTruthy();
    expect(screen.getByText(".mcp.json")).toBeTruthy();
    expect(screen.getByText(".: pytest")).toBeTruthy();
  });

  it("says an empty folder still asks the question", () => {
    render(<TrustStep items={[]} onChoose={vi.fn()} />);

    expect(
      screen.getByText(/No settings or instructions for agents were found/)
    ).toBeTruthy();
  });

  it("hands the choice to the caller", () => {
    const onChoose = vi.fn();
    render(<TrustStep items={[]} onChoose={onChoose} />);

    fireEvent.click(screen.getByRole("button", { name: "Trust" }));
    fireEvent.click(screen.getByRole("button", { name: "Keep restricted" }));

    expect(onChoose.mock.calls).toEqual([[true], [false]]);
  });
});
