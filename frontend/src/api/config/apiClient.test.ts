import { afterEach, describe, expect, it, vi } from "vitest";

function jsonResponse(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

describe("auth gating", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.resetModules();
  });

  it("sends /api/runs only after the health check resolved, fetching health once", async () => {
    const calls: string[] = [];
    let resolveHealth!: (response: Response) => void;
    const healthResponse = new Promise<Response>((resolve) => {
      resolveHealth = resolve;
    });

    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      calls.push(url);
      if (url.startsWith("/api/health")) {
        return healthResponse;
      }
      return Promise.resolve(jsonResponse([]));
    });
    vi.stubGlobal("fetch", fetchMock);
    vi.stubGlobal("window", {
      location: {
        href: "http://localhost:5173/",
        protocol: "http:",
        host: "localhost:5173",
      },
      history: { state: null, replaceState: vi.fn() },
    });

    const { fetchHealth } = await import("./apiClient");
    const { listRuns } = await import("../RunsApi");

    const runsPromise = listRuns();
    await Promise.resolve();
    await Promise.resolve();

    // /api/runs must not be sent while the health exchange is still pending.
    expect(calls).toEqual(["/api/health"]);

    resolveHealth?.(
      jsonResponse({
        status: "ok",
        root: "/workspace",
        meta_dir: "/workspace/meta",
      })
    );
    await expect(runsPromise).resolves.toEqual([]);
    expect(calls).toEqual(["/api/health", "/api/runs"]);

    await listRuns();
    await fetchHealth();
    expect(calls.filter((url) => url.startsWith("/api/health"))).toHaveLength(
      1
    );
  });
});

describe("error messages", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.resetModules();
  });

  it("shows the reason of a validation error, not a bare status", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) =>
        Promise.resolve(
          String(input).startsWith("/api/health")
            ? jsonResponse({ status: "ok" })
            : new Response(
                JSON.stringify({
                  detail: [
                    {
                      loc: ["body", "permission_mode"],
                      msg: "Input should be 'default', 'acceptEdits' or 'auto'",
                    },
                  ],
                }),
                { status: 422, headers: { "Content-Type": "application/json" } }
              )
        )
      )
    );
    const { apiPost } = await import("./apiClient");
    await expect(apiPost("/api/sessions", {})).rejects.toThrow(
      "permission_mode: Input should be 'default', 'acceptEdits' or 'auto'"
    );
  });
});

describe("client error reporting", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.resetModules();
  });

  it("reports a failed API call to /api/client-log and never for a 401", async () => {
    const calls: Array<{ url: string; body?: string; keepalive?: boolean }> =
      [];
    const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      calls.push({
        url,
        body: init?.body as string | undefined,
        keepalive: init?.keepalive,
      });
      if (url.startsWith("/api/health")) {
        return Promise.resolve(jsonResponse({ status: "ok" }));
      }
      if (url.startsWith("/api/client-log")) {
        return Promise.resolve(jsonResponse({ status: "logged" }));
      }
      const status = url.includes("forbidden") ? 401 : 500;
      return Promise.resolve(
        new Response(JSON.stringify({ detail: "boom" }), {
          status,
          headers: { "Content-Type": "application/json" },
        })
      );
    });
    vi.stubGlobal("fetch", fetchMock);
    vi.stubGlobal("window", {
      location: {
        href: "http://localhost:5173/p/x",
        protocol: "http:",
        host: "localhost:5173",
      },
      history: { state: null, replaceState: vi.fn() },
    });

    const { apiGet } = await import("./apiClient");
    await expect(apiGet("/api/runs")).rejects.toThrow("boom");
    await expect(apiGet("/api/forbidden")).rejects.toThrow();

    const reports = calls.filter((call) =>
      call.url.startsWith("/api/client-log")
    );
    expect(reports).toHaveLength(1);
    expect(JSON.parse(reports[0].body ?? "{}")).toEqual({
      path: "/api/runs",
      status: 500,
      message: "boom",
    });
    // a page that reloads right after an error must not abort the report
    expect(reports[0].keepalive).toBe(true);
  });
});
