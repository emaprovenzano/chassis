// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import "@/libs/lang/i18n";
import Banner from "./Banner";

afterEach(cleanup);

describe("Banner", () => {
  it("is one line without a title: text, actions, close", () => {
    const onClose = vi.fn();
    const { container } = render(
      <Banner
        variant="warn"
        onClose={onClose}
        action={<button type="button">Undo</button>}
      >
        Edited outside
      </Banner>
    );

    expect(container.querySelector(".banner--card")).toBeNull();
    expect(screen.getByText("Edited outside")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Undo" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("is a card with a title: head, body, actions below", () => {
    const { container } = render(
      <Banner
        variant="danger"
        title="Blocked"
        action={
          <>
            <button type="button">Later</button>
            <button type="button">Open</button>
          </>
        }
      >
        Body text
      </Banner>
    );

    expect(
      container.querySelector(".banner--card.banner--danger")
    ).toBeTruthy();
    expect(container.querySelector(".banner__head")?.textContent).toBe(
      "Blocked"
    );
    expect(container.querySelector(".banner__body")?.textContent).toBe(
      "Body text"
    );
    expect(container.querySelectorAll(".banner__actions button")).toHaveLength(
      2
    );
    expect(screen.queryByRole("button", { name: "Dismiss" })).toBeNull();
  });

  it("has no body or actions block when there is nothing to put in", () => {
    const { container } = render(<Banner title="Saved" variant="success" />);

    expect(container.querySelector(".banner__body")).toBeNull();
    expect(container.querySelector(".banner__actions")).toBeNull();
  });
});
