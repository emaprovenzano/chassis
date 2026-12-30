import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

interface Call {
  url: string;
  method: string;
  body: string | undefined;
}

let calls: Call[] = [];

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function sessionSummary() {
  return {
    run_id: "S-1",
    task: "session",
    kind: "session",
    connection: "deepseek",
    model: "deepseek-v4-flash",
    cwd: "/workspace",
    status: "idle",
    started_at: "2026-10-20T10:00:00Z",
    repo: null,
    branch: null,
    pid: null,
    ended_at: null,
    parent: null,
    effective_status: "idle",
    elapsed_s: 0,
    now: null,
    cost_usd: null,
    num_turns: null,
  };
}

function respond(url: string, method: string): unknown {
  if (url.startsWith("/api/health")) {
    return { status: "ok", root: "/workspace", meta_dir: "/workspace/meta" };
  }
  if (url === "/api/connections") {
    return [
      {
        id: "deepseek",
        label: "DeepSeek",
        engine: "claude-code",
        models: ["deepseek-v4-flash"],
        default_model: "deepseek-v4-flash",
        available: true,
        reason: null,
      },
    ];
  }
  if (url === "/api/sessions" && method === "POST") {
    return sessionSummary();
  }
  if (url.endsWith("/messages") || url.endsWith("/interrupt")) {
    return { status: "accepted" };
  }
  if (url.endsWith("/permission-mode")) {
    return { mode: "auto" };
  }
  if (/\/approvals\/[^/]+$/.test(url)) {
    return { approval_id: "ap-1", decision: "allow" };
  }
  if (url.endsWith("/approvals")) {
    return [];
  }
  if (url.endsWith("/close") || method === "DELETE") {
    return { status: "closed", session_id: "S-1" };
  }
  return {};
}

function requestCall(method: string, path: string): Call {
  const call = calls.find(
    (item) => item.method === method && item.url === path
  );
  if (!call) {
    throw new Error(`missing ${method} ${path}; saw ${JSON.stringify(calls)}`);
  }
  return call;
}

beforeEach(() => {
  calls = [];
  vi.resetModules();
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      calls.push({
        url,
        method,
        body: typeof init?.body === "string" ? init.body : undefined,
      });
      return Promise.resolve(jsonResponse(respond(url, method)));
    })
  );
  vi.stubGlobal("window", {
    location: {
      href: "http://localhost:5173/",
      protocol: "http:",
      host: "localhost:5173",
    },
    history: { state: null, replaceState: vi.fn() },
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("sessions client", () => {
  it("sends the expected request shapes", async () => {
    const api = await import("./SessionsApi");

    const summary = await api.createSession({
      connection: "deepseek",
      model: "deepseek-v4-flash",
      permission_mode: "acceptEdits",
    });
    expect(summary).toMatchObject({ run_id: "S-1", kind: "session" });
    expect(JSON.parse(requestCall("POST", "/api/sessions").body ?? "")).toEqual(
      {
        connection: "deepseek",
        model: "deepseek-v4-flash",
        permission_mode: "acceptEdits",
      }
    );

    await api.sendMessage("S-1", "hello");
    expect(
      JSON.parse(requestCall("POST", "/api/sessions/S-1/messages").body ?? "")
    ).toEqual({
      text: "hello",
    });

    await api.interruptSession("S-1");
    expect(
      JSON.parse(requestCall("POST", "/api/sessions/S-1/interrupt").body ?? "")
    ).toEqual({});

    await api.setPermissionMode("S-1", "auto");
    expect(
      JSON.parse(
        requestCall("POST", "/api/sessions/S-1/permission-mode").body ?? ""
      )
    ).toEqual({ mode: "auto" });

    await api.resolveApproval("S-1", "ap-1", "allow_always", "trusted");
    expect(
      JSON.parse(
        requestCall("POST", "/api/sessions/S-1/approvals/ap-1").body ?? ""
      )
    ).toEqual({ decision: "allow_always", message: "trusted" });

    await api.resolveApproval("S-1", "ap-2", "deny");
    expect(
      JSON.parse(
        requestCall("POST", "/api/sessions/S-1/approvals/ap-2").body ?? ""
      )
    ).toEqual({ decision: "deny" });

    await expect(api.closeSession("S-1")).resolves.toMatchObject({
      status: "closed",
    });
    requestCall("POST", "/api/sessions/S-1/close");
    await expect(api.deleteSession("S-2")).resolves.toMatchObject({
      status: "closed",
    });
    expect(requestCall("DELETE", "/api/sessions/S-2").body).toBeUndefined();
    await api.pinSession("S-1", true);
    expect(
      JSON.parse(requestCall("POST", "/api/sessions/S-1/pin").body ?? "")
    ).toEqual({
      pinned: true,
    });
    await api.listTrash();
    requestCall("GET", "/api/trash");
    await api.restoreTrashed("S-2");
    requestCall("POST", "/api/trash/S-2/restore");
    await api.emptyTrash();
    requestCall("DELETE", "/api/trash");

    const connections = await api.listConnections();
    expect(connections).toHaveLength(1);
    expect(connections[0]).toMatchObject({ id: "deepseek", available: true });
  });

  it("exchanges the token once before the first session request", async () => {
    const api = await import("./SessionsApi");
    await api.listConnections();

    expect(calls.map((call) => `${call.method} ${call.url}`)).toEqual([
      "GET /api/health",
      "GET /api/connections",
    ]);
  });

  it("surfaces a 409 as an ApiError with its detail", async () => {
    vi.resetModules();
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        if (String(input).startsWith("/api/health")) {
          return Promise.resolve(
            jsonResponse({
              status: "ok",
              root: "/workspace",
              meta_dir: "/workspace/meta",
            })
          );
        }
        return Promise.resolve(
          jsonResponse({ detail: "turn in progress" }, 409)
        );
      })
    );
    const { sendMessage } = await import("./SessionsApi");
    const { ApiError } = await import("./config/apiClient");

    const failure = sendMessage("S-1", "hello");
    await expect(failure).rejects.toBeInstanceOf(ApiError);
    await expect(failure).rejects.toMatchObject({
      status: 409,
      message: "turn in progress",
    });
  });

  it("sends the attachment ids with a message", async () => {
    const api = await import("./SessionsApi");

    await api.sendMessage("S-1", "look", ["att-0123456789abcdef"]);

    expect(
      JSON.parse(requestCall("POST", "/api/sessions/S-1/messages").body ?? "")
    ).toEqual({ text: "look", attachments: ["att-0123456789abcdef"] });
  });
});
