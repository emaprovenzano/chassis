// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

beforeEach(() => {
  vi.resetModules();
});
afterEach(() => {
  vi.unstubAllGlobals();
});

describe("pageActivity", () => {
  it("is active outside a shell and follows the document visibility", async () => {
    const { isPageActive, subscribePageActive } =
      await import("./usePageActive");
    expect(isPageActive()).toBe(true);
    const changes = vi.fn();
    const off = subscribePageActive(changes);
    Object.defineProperty(document, "visibilityState", {
      value: "hidden",
      configurable: true,
    });
    document.dispatchEvent(new Event("visibilitychange"));
    expect(isPageActive()).toBe(false);
    Object.defineProperty(document, "visibilityState", {
      value: "visible",
      configurable: true,
    });
    document.dispatchEvent(new Event("visibilitychange"));
    expect(isPageActive()).toBe(true);
    expect(changes).toHaveBeenCalledTimes(2);
    off();
  });

  it("rests while another tab of the shell is in front (embedded frame)", async () => {
    window.history.pushState(null, "", "/p/alpha-111111");
    const route = await import("@/services/RouteService");
    route.resetProjectId();
    vi.spyOn(route, "isEmbedded").mockReturnValue(true);
    vi.spyOn(window.parent, "postMessage").mockImplementation(() => undefined);
    const { isPageActive } = await import("./usePageActive");
    expect(isPageActive()).toBe(true);
    const tabs = (active: string | null) =>
      window.dispatchEvent(
        new MessageEvent("message", {
          origin: window.location.origin,
          data: {
            chassis: true,
            t: "tabs",
            open: ["alpha-111111", "beta-222222"],
            active,
          },
        })
      );
    tabs("beta-222222");
    expect(isPageActive()).toBe(false);
    tabs("alpha-111111");
    expect(isPageActive()).toBe(true);
    tabs(null); // Home in front
    expect(isPageActive()).toBe(false);
  });
});
