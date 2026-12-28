// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

class FakeSource {
  static all: FakeSource[] = [];
  listeners: Record<string, (e: MessageEvent) => void> = {};
  closed = false;
  url: string;
  constructor(url: string) {
    this.url = url;
    FakeSource.all.push(this);
  }
  addEventListener(name: string, fn: (e: MessageEvent) => void) {
    this.listeners[name] = fn;
  }
  close() {
    this.closed = true;
  }
  emit(data: unknown) {
    this.listeners.projects?.({ data: JSON.stringify(data) } as MessageEvent);
  }
}

beforeEach(() => {
  FakeSource.all = [];
  vi.resetModules();
  vi.stubGlobal("EventSource", FakeSource);
  vi.stubGlobal(
    "fetch",
    vi.fn(() =>
      Promise.resolve(
        new Response("{}", { headers: { "Content-Type": "application/json" } })
      )
    )
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("subscribeLive", () => {
  it("opens one EventSource for any number of subscribers and closes it with the last", async () => {
    const { subscribeLive } = await import("./LiveFeedService");
    const seen: unknown[] = [];
    const off1 = subscribeLive((p) => seen.push(["a", p.user_proposals]));
    const off2 = subscribeLive((p) => seen.push(["b", p.user_proposals]));
    await vi.waitFor(() => expect(FakeSource.all).toHaveLength(1));
    FakeSource.all[0].emit({ projects: {}, user_proposals: 2 });
    expect(seen).toEqual([
      ["a", 2],
      ["b", 2],
    ]);
    off1();
    expect(FakeSource.all[0].closed).toBe(false);
    off2();
    expect(FakeSource.all[0].closed).toBe(true);
  });

  it("gives a late subscriber the last payload without a second stream", async () => {
    const { subscribeLive } = await import("./LiveFeedService");
    subscribeLive(() => undefined);
    await vi.waitFor(() => expect(FakeSource.all).toHaveLength(1));
    FakeSource.all[0].emit({ projects: { p: { running: 1, needs_you: 0 } } });
    const late = vi.fn();
    subscribeLive(late);
    expect(late).toHaveBeenCalledWith({
      projects: { p: { running: 1, needs_you: 0 } },
    });
    expect(FakeSource.all).toHaveLength(1);
  });
});
