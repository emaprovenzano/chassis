// @vitest-environment jsdom
import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { resetProjectId } from "@/services/RouteService";
import { DRAFT_SAVE_MS } from "@/utils/DraftUtils";
import { saveDraftFor, usePersistedDraft } from "./usePersistedDraft";

describe("usePersistedDraft", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    window.localStorage.clear();
  });
  afterEach(() => {
    vi.useRealTimers();
    window.history.pushState(null, "", "/");
    resetProjectId();
  });

  it("keeps the drafts of two projects apart", () => {
    window.history.pushState(null, "", "/p/alpha-1/");
    resetProjectId();
    const { result } = renderHook(() => usePersistedDraft("home"));
    act(() => result.current[1]("for alpha"));
    act(() => {
      vi.advanceTimersByTime(DRAFT_SAVE_MS);
    });
    expect(window.localStorage.getItem("chassis.draft.alpha-1.home")).toBe(
      "for alpha"
    );
    window.history.pushState(null, "", "/p/beta-2/");
    resetProjectId();
    expect(renderHook(() => usePersistedDraft("home")).result.current[0]).toBe(
      ""
    );
  });

  it("a draft saved for a project from outside it (the onboarding) is the one its home shows", () => {
    saveDraftFor("alpha-1", "home", "pasted message");
    expect(window.localStorage.getItem("chassis.draft.alpha-1.home")).toBe(
      "pasted message"
    );
    window.history.pushState(null, "", "/p/alpha-1/");
    resetProjectId();
    expect(renderHook(() => usePersistedDraft("home")).result.current[0]).toBe(
      "pasted message"
    );
  });

  it("restores the stored draft", () => {
    window.localStorage.setItem("chassis.draft.a", "hello");
    const { result } = renderHook(() => usePersistedDraft("a"));
    expect(result.current[0]).toBe("hello");
  });

  it("debounces writes", () => {
    const { result } = renderHook(() => usePersistedDraft("a"));
    act(() => result.current[1]("h"));
    act(() => result.current[1]("hi"));
    expect(window.localStorage.getItem("chassis.draft.a")).toBeNull();
    act(() => vi.advanceTimersByTime(DRAFT_SAVE_MS));
    expect(window.localStorage.getItem("chassis.draft.a")).toBe("hi");
  });

  it("removes the entry when cleared", () => {
    window.localStorage.setItem("chassis.draft.a", "x");
    const { result } = renderHook(() => usePersistedDraft("a"));
    act(() => result.current[1](""));
    expect(window.localStorage.getItem("chassis.draft.a")).toBeNull();
  });

  it("flushes on unmount", () => {
    const { result, unmount } = renderHook(() => usePersistedDraft("a"));
    act(() => result.current[1]("pending"));
    unmount();
    expect(window.localStorage.getItem("chassis.draft.a")).toBe("pending");
  });
});
