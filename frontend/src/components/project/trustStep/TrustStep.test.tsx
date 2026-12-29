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

  it("shows the choice when given a value, with a status line that can change", () => {
    const onChoose = vi.fn();
    const { rerender } = render(
      <TrustStep items={[]} onChoose={onChoose} value={null} />
    );
    const trust = screen.getByRole("button", { name: "Trust" });
    const restricted = screen.getByRole("button", { name: "Keep restricted" });
    expect(trust.getAttribute("aria-pressed")).toBe("false");
    expect(restricted.getAttribute("aria-pressed")).toBe("false");
    expect(trust.className).not.toContain("button--primary");
    expect(restricted.className).not.toContain("button--primary");
    expect(screen.getByRole("status").textContent).toBe("");

    fireEvent.click(trust);
    expect(onChoose).toHaveBeenCalledWith(true);
    rerender(<TrustStep items={[]} onChoose={onChoose} value={true} />);
    expect(
      screen.getByRole("button", { name: "Trust" }).getAttribute("aria-pressed")
    ).toBe("true");
    expect(screen.getByRole("button", { name: "Trust" }).className).toContain(
      "button--primary"
    );
    expect(
      screen.getByRole("button", { name: "Trust" }).querySelector("svg")
    ).toBeTruthy();
    expect(
      screen.getByRole("button", { name: "Keep restricted" }).className
    ).not.toContain("button--primary");
    expect(screen.getByRole("status").textContent).toBe(
      "This project will be trusted."
    );

    fireEvent.click(restricted);
    expect(onChoose).toHaveBeenCalledWith(false);
    rerender(<TrustStep items={[]} onChoose={onChoose} value={false} />);
    expect(
      screen
        .getByRole("button", { name: "Keep restricted" })
        .getAttribute("aria-pressed")
    ).toBe("true");
    expect(
      screen.getByRole("button", { name: "Keep restricted" }).className
    ).toContain("button--primary");
    expect(
      screen
        .getByRole("button", { name: "Keep restricted" })
        .querySelector("svg")
    ).toBeTruthy();
    expect(
      screen.getByRole("button", { name: "Trust" }).getAttribute("aria-pressed")
    ).toBe("false");
    expect(
      screen.getByRole("button", { name: "Trust" }).querySelector("svg")
    ).toBeNull();
    expect(screen.getByRole("status").textContent).toBe(
      "This project will stay restricted; you can trust it later."
    );
  });

  it("without a value it stays the plain pair: no aria-pressed and no status", () => {
    render(<TrustStep items={[]} onChoose={vi.fn()} />);

    const trust = screen.getByRole("button", { name: "Trust" });
    expect(trust.getAttribute("aria-pressed")).toBeNull();
    expect(trust.className).toContain("button--primary");
    expect(
      screen
        .getByRole("button", { name: "Keep restricted" })
        .getAttribute("aria-pressed")
    ).toBeNull();
    expect(screen.queryByRole("status")).toBeNull();
  });
});
