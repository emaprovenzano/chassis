// @vitest-environment jsdom
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import Modal from "./Modal";

afterEach(cleanup);

describe("Modal", () => {
  it("closes on Escape, only the top one when two are open", () => {
    const below = vi.fn();
    const top = vi.fn();
    render(
      <>
        <Modal onClose={below} aria-label="below" />
        <Modal onClose={top} aria-label="top" />
      </>
    );
    fireEvent.keyDown(document, { key: "Escape" });
    expect(top).toHaveBeenCalledTimes(1);
    expect(below).not.toHaveBeenCalled();
  });

  it("does not close on another key, a handled Escape, or without onClose", () => {
    const onClose = vi.fn();
    render(<Modal onClose={onClose} aria-label="one" />);
    fireEvent.keyDown(document, { key: "Enter" });
    const handled = new KeyboardEvent("keydown", {
      key: "Escape",
      cancelable: true,
    });
    handled.preventDefault();
    document.dispatchEvent(handled);
    expect(onClose).not.toHaveBeenCalled();

    cleanup();
    render(<Modal aria-label="fixed" />);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).not.toHaveBeenCalled();
  });
});

describe("Modal fit", () => {
  let natural = 300;
  let reduced = false;

  beforeEach(() => {
    natural = 300;
    reduced = false;
    vi.stubGlobal("matchMedia", () => ({ matches: reduced }));
    vi.stubGlobal("requestAnimationFrame", (run: () => void) => {
      run();
      return 1;
    });
    // 100 px as it stands, the content's height once the height is released
    vi.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockImplementation(
      function (this: HTMLElement) {
        return this.style.getPropertyValue("--modal-h") === "auto"
          ? natural
          : 100;
      }
    );
  });
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  const shell = () => screen.getByRole("dialog");
  const height = () => shell().style.getPropertyValue("--modal-h");

  it("fits the content and follows it when the content changes", async () => {
    const { rerender } = render(
      <Modal aria-label="fit">
        <p>one</p>
      </Modal>
    );
    expect(height()).toBe("300px");

    natural = 420;
    await act(async () => {
      rerender(
        <Modal aria-label="fit">
          <p>one</p>
          <p>two</p>
        </Modal>
      );
      await Promise.resolve();
    });
    expect(height()).toBe("420px");
    // a resize, not a jump: the slide is on (the body does not scroll meanwhile)
    expect(shell().hasAttribute("data-resizing")).toBe(true);
    expect(shell().style.transition).toBe("");
  });

  it("changes the height at once with reduced motion", async () => {
    reduced = true;
    const { rerender } = render(
      <Modal aria-label="fit">
        <p>one</p>
      </Modal>
    );
    natural = 420;
    await act(async () => {
      rerender(
        <Modal aria-label="fit">
          <p>one</p>
          <p>two</p>
        </Modal>
      );
      await Promise.resolve();
    });
    expect(height()).toBe("420px");
    expect(shell().style.transition).toBe("none");
    expect(shell().hasAttribute("data-resizing")).toBe(false);
  });
});
