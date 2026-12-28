// @vitest-environment jsdom
import { act, renderHook } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { LivePayload } from "@/services/LiveFeedService";
import { useUpdatesVersion } from "./useUpdatesVersion";

let emit: (payload: LivePayload) => void = () => undefined;

vi.mock("@/services/LiveFeedService", () => ({
  subscribeLive: (listener: (payload: LivePayload) => void) => {
    emit = listener;
    return () => undefined;
  },
}));

describe("useUpdatesVersion", () => {
  it("is undefined until the stream carries the value, then follows it", () => {
    const { result } = renderHook(() => useUpdatesVersion());
    expect(result.current).toBeUndefined();

    act(() => emit({ projects: {} })); // no updates in this payload: nothing yet
    expect(result.current).toBeUndefined();

    act(() => emit({ projects: {}, updates: 0 }));
    expect(result.current).toBe(0);

    act(() => emit({ projects: {}, updates: 1 }));
    expect(result.current).toBe(1);
  });
});
