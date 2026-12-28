// @vitest-environment jsdom
import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { withStore } from "@/testing/withStore";
import { useServerWatch } from "./useServerWatch";

describe("useServerWatch", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("goes offline on the first unreachable poll without reloading", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockRejectedValue(new TypeError("Failed to fetch"))
    );
    const reload = vi.fn();
    const { result } = renderHook(() => useServerWatch(reload), {
      wrapper: withStore,
    });
    expect(result.current.offline).toBe(false);
    await act(() => vi.advanceTimersByTimeAsync(3000));
    expect(result.current.offline).toBe(true);
    await act(() => vi.advanceTimersByTimeAsync(6000));
    expect(reload).not.toHaveBeenCalled();
  });

  it("goes offline when the server answers 404", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response("not found", { status: 404 }))
    );
    const { result } = renderHook(() => useServerWatch(vi.fn()), {
      wrapper: withStore,
    });
    await act(() => vi.advanceTimersByTimeAsync(3000));
    expect(result.current.offline).toBe(true);
  });

  it("clears the offline flag and notifies once the server is back", async () => {
    const fetchMock = vi
      .fn()
      .mockRejectedValueOnce(new TypeError("Failed to fetch"))
      .mockResolvedValue(new Response("{}", { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    const reload = vi.fn();
    const { result } = renderHook(() => useServerWatch(reload), {
      wrapper: withStore,
    });
    await act(() => vi.advanceTimersByTimeAsync(3000));
    expect(result.current.offline).toBe(true);
    await act(() => vi.advanceTimersByTimeAsync(1500));
    expect(result.current.offline).toBe(false);
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("stays online but flags 401 as unauthorized", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response("no", { status: 401 }))
    );
    const reload = vi.fn();
    const { result } = renderHook(() => useServerWatch(reload), {
      wrapper: withStore,
    });
    await act(() => vi.advanceTimersByTimeAsync(12000));
    expect(result.current.offline).toBe(false);
    expect(result.current.unauthorized).toBe(true);
    expect(reload).not.toHaveBeenCalled();
  });
});
