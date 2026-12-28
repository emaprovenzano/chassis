// @vitest-environment jsdom
import { cleanup, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderApp } from "@/testing/renderRoute";
import { EMPTY_CONTEXT_SCAN } from "@/testing/context";

const HEALTH_ROOT = "/srv/acme";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function stubApi(project: { name?: string; fail?: boolean }) {
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url === "/api/context/scan") {
        return Promise.resolve(jsonResponse(EMPTY_CONTEXT_SCAN));
      }
      if (url.startsWith("/api/health")) {
        return Promise.resolve(
          jsonResponse({
            status: "ok",
            root: HEALTH_ROOT,
            meta_dir: `${HEALTH_ROOT}/demo-notes`,
          })
        );
      }
      if (url.startsWith("/api/project")) {
        return project.fail
          ? Promise.resolve(jsonResponse({ detail: "unavailable" }, 500))
          : Promise.resolve(
              jsonResponse({
                name: project.name,
                root: HEALTH_ROOT,
                meta_dir: `${HEALTH_ROOT}/demo-notes`,
              })
            );
      }
      return Promise.resolve(jsonResponse([]));
    })
  );
}

beforeEach(() => {
  // The top bar is the phone chrome now: this file tests it at the phone breakpoint.
  window.matchMedia = vi.fn((query: string) => ({
    matches: query.includes("max-width: 720px"),
    media: "",
    onchange: null,
    addListener: vi.fn(),
    removeListener: vi.fn(),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })) as unknown as typeof window.matchMedia;
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  document.title = "";
});

/** The phone top bar: the home page also has its own header now. */
function topBar(): HTMLElement {
  const node = document.querySelector("header.top");
  if (!node) {
    throw new Error("no top bar");
  }
  return node as HTMLElement;
}

describe("TopBar brand", () => {
  it("renders chassis / <project name from /api/project>", async () => {
    stubApi({ name: "demo-project" });
    renderApp();

    const header = topBar();
    expect(
      within(header).getByText("chassis", { selector: ".brand" })
    ).toBeTruthy();
    expect(within(header).getByText("/", { selector: ".sep" })).toBeTruthy();
    expect(
      await within(header).findByText("demo-project", { selector: ".pn" })
    ).toBeTruthy();
    await waitFor(() => expect(document.title).toBe("chassis · demo-project"));
  });

  it("shows the default name when /api/project fails", async () => {
    stubApi({ fail: true });
    renderApp();

    const header = topBar();
    expect(
      await within(header).findByText("chassis", { selector: ".pn" })
    ).toBeTruthy();
  });
});
