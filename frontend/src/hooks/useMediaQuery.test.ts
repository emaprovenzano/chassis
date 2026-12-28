// @vitest-environment jsdom
import { act, renderHook } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { useMediaQuery } from "./useMediaQuery";

const real = window.matchMedia;

afterEach(() => {
  window.matchMedia = real;
});

/** A media query list a test can flip, telling the hook as a window resize would. */
function fakeMedia(initial: boolean) {
  const listeners = new Set<() => void>();
  const list = {
    matches: initial,
    media: "",
    onchange: null,
    addEventListener: (_event: string, listener: () => void) =>
      listeners.add(listener),
    removeEventListener: (_event: string, listener: () => void) =>
      listeners.delete(listener),
    dispatchEvent: vi.fn(),
    addListener: vi.fn(),
    removeListener: vi.fn(),
    flip(matches: boolean) {
      list.matches = matches;
      listeners.forEach((listener) => listener());
    },
  };
  return list;
}

it("reads a media query and follows it as the window changes", () => {
  const list = fakeMedia(false);
  const matchMedia = vi.fn(() => list);
  window.matchMedia = matchMedia as unknown as typeof window.matchMedia;

  const { result } = renderHook(() => useMediaQuery("(min-width: 1300px)"));

  expect(result.current).toBe(false);
  expect(matchMedia).toHaveBeenCalledWith("(min-width: 1300px)");

  act(() => list.flip(true));
  expect(result.current).toBe(true);

  act(() => list.flip(false));
  expect(result.current).toBe(false);
});

it("is false without matchMedia", () => {
  window.matchMedia = undefined as unknown as typeof window.matchMedia;

  const { result } = renderHook(() => useMediaQuery("(min-width: 1300px)"));

  expect(result.current).toBe(false);
});
