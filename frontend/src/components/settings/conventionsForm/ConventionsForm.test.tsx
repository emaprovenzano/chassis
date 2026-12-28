// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ChecksForm } from "./ConventionsForm";

afterEach(cleanup);

describe("ChecksForm", () => {
  it("puts the Add command button in its own row under the list, with the folder hint", () => {
    render(
      <ChecksForm
        value={[{ repo: "demo-api", cmd: "uv run pytest -q" }]}
        onChange={vi.fn()}
      />
    );

    // the spacing itself is in the stylesheet (jsdom does not load it): the hook is this row
    const add = screen.getByRole("button", { name: "Add command" });
    expect(add.closest(".conv-checks__foot")).toBeTruthy();
    expect(
      screen.getByText(/where to run the command/).closest(".conv-checks__foot")
    ).toBe(add.closest(".conv-checks__foot"));
  });
});
