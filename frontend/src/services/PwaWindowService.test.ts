// @vitest-environment jsdom
import { describe, expect, it, vi } from "vitest";
import { openInAppWindow, openNamedWindow } from "./PwaWindowService";

const url = "http://127.0.0.1:8765/p/x?solo=1";
const fakeWindow = {} as Window;

describe("openNamedWindow", () => {
  it("uses the popup form first and stops there", () => {
    const open = vi.fn().mockReturnValue(fakeWindow);
    const click = vi.fn();
    expect(openNamedWindow(url, "w1", { open, click })).toBe("popup");
    expect(open).toHaveBeenCalledTimes(1);
    expect(open).toHaveBeenCalledWith(url, "w1", "popup");
    expect(click).not.toHaveBeenCalled();
  });

  it("falls back to a named window without features, then to an anchor click", () => {
    const open = vi
      .fn()
      .mockReturnValueOnce(null)
      .mockReturnValueOnce(fakeWindow);
    const click = vi.fn();
    expect(openNamedWindow(url, "w1", { open, click })).toBe("named");
    expect(open).toHaveBeenLastCalledWith(url, "w1");
    expect(click).not.toHaveBeenCalled();

    open.mockReset().mockReturnValue(null);
    expect(openNamedWindow(url, "w1", { open, click })).toBe("anchor");
    expect(click).toHaveBeenCalledWith(url, "w1");
  });
});

describe("openInAppWindow", () => {
  it("asks the chassis window and reports what it answered", async () => {
    const open_window = vi.fn().mockResolvedValue(true);
    expect(await openInAppWindow(url, { open_window })).toBe(true);
    expect(open_window).toHaveBeenCalledWith(url);
    expect(await openInAppWindow(url, { open_window: async () => false })).toBe(
      false
    );
  });

  it("is false outside the chassis window and when the call fails", async () => {
    expect(await openInAppWindow(url, undefined)).toBe(false);
    expect(await openInAppWindow(url, {})).toBe(false);
    const broken = vi.fn().mockRejectedValue(new Error("gone"));
    expect(await openInAppWindow(url, { open_window: broken })).toBe(false);
  });
});
