// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import FileMentions from "./FileMentions";

afterEach(cleanup);

describe("FileMentions", () => {
  it("shows an @ file as a card with its path as second line and removes the mention", () => {
    const onChange = vi.fn();
    render(
      <FileMentions
        text="look at @src/app.ts please"
        paths={["src/app.ts"]}
        onChange={onChange}
      />
    );

    expect(screen.getByText("app.ts")).toBeTruthy();
    expect(screen.getByText("src/app.ts")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Remove app.ts" }));
    expect(onChange).toHaveBeenCalledWith("look at please");
  });

  it("renders nothing without a known mention", () => {
    const { container } = render(
      <FileMentions
        text="hello @nope.ts"
        paths={["src/app.ts"]}
        onChange={vi.fn()}
      />
    );
    expect(container.firstChild).toBeNull();
  });
});
