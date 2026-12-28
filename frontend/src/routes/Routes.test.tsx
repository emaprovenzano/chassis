// @vitest-environment jsdom
import { cleanup, screen } from "@testing-library/react";
import { render } from "@/testing/render";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { resetProjectId } from "@/services/RouteService";
import { appRoutes } from "@/routes/Routes";

function json(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    headers: { "Content-Type": "application/json" },
  });
}

beforeEach(() => {
  window.localStorage.clear();
  window.history.pushState(null, "", "/");
  resetProjectId();
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url === "/api/projects") return Promise.resolve(json([]));
      if (url === "/api/app-settings")
        return Promise.resolve(json({ language: "en", user_name: "Ada" }));
      return Promise.resolve(json({ status: "ok" }));
    })
  );
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("route table", () => {
  it("renders the shell home at / through the real routes", async () => {
    const router = createMemoryRouter(appRoutes(false), {
      initialEntries: ["/"],
    });
    render(<RouterProvider router={router} />);
    expect(await screen.findByRole("tablist")).toBeTruthy();
    expect(router.state.location.pathname).toBe("/");
  });
});
