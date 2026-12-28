// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("react-dom", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react-dom")>();
  return { ...actual, flushSync: vi.fn(actual.flushSync) };
});

import { flushSync } from "react-dom";
import { withViewTransition } from "./ViewTransitionUtils";

type TransitionDocument = {
  startViewTransition?: (callback: () => void) => unknown;
};

afterEach(() => {
  document.body.innerHTML = "";
  (document as unknown as TransitionDocument).startViewTransition = undefined;
  vi.clearAllMocks();
});

describe("withViewTransition", () => {
  it("commits the update inside the transition, before its callback returns", () => {
    let captured = "";
    (document as unknown as TransitionDocument).startViewTransition = (
      callback
    ) => {
      callback();
      // startViewTransition captures the DOM when its callback returns.
      captured = document.body.textContent ?? "";
      return {};
    };

    withViewTransition(() => {
      const line = document.createElement("p");
      line.textContent = "after";
      document.body.append(line);
    });

    // A React setState in the callback must reach the DOM synchronously: flushSync does it.
    expect(flushSync).toHaveBeenCalledTimes(1);
    expect(captured).toBe("after");
  });

  it("runs the update directly when the webview has no view transitions", () => {
    const update = vi.fn();

    withViewTransition(update);

    expect(update).toHaveBeenCalledTimes(1);
    expect(flushSync).not.toHaveBeenCalled();
  });
});
