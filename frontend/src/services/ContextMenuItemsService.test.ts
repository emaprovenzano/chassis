import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import { makeRun } from "@/testing/runs";

interface Call {
  url: string;
  method: string;
  body: string | undefined;
}

let calls: Call[] = [];

function jsonResponse(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

function run(
  overrides: Partial<RunSummary> & Pick<RunSummary, "run_id">
): RunSummary {
  return makeRun({
    task: "S-00009",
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
    ...overrides,
  });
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
      if (url.startsWith("/api/health")) {
        calls.push({ url, method, body: undefined });
        return Promise.resolve(
          jsonResponse({
            status: "ok",
            root: "/workspace",
            meta_dir: "/workspace/meta",
          })
        );
      }
      calls.push({
        url,
        method,
        body: typeof init?.body === "string" ? init.body : undefined,
      });
      return Promise.resolve(
        jsonResponse({
          run_id: "S-1",
          kind: "session",
          effective_status: "idle",
          started_at: "2026-10-20T10:00:00Z",
        })
      );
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

describe("contextMenuItems", () => {
  it("offers close for active sessions and mark done for finished ones", async () => {
    const { contextMenuItems } = await import("./ContextMenuItemsService");

    expect(
      contextMenuItems(run({ run_id: "S-1" })).map((item) => item.label)
    ).toEqual([
      "Open",
      "Rename",
      "Fork",
      "Pin (keep from deletion)",
      "Close",
      "Archive",
      "Copy session id",
      "Delete…",
    ]);
    // an archived session is not offered Archive again
    expect(
      contextMenuItems(run({ run_id: "S-4", archived: true })).map(
        (item) => item.action
      )
    ).not.toContain("archive");
    const pinned = contextMenuItems(run({ run_id: "S-3", pinned: true }));
    expect(pinned.map((item) => item.action)).toContain("unpin");
    expect(pinned.map((item) => item.action)).not.toContain("delete");
    expect(
      contextMenuItems(
        run({ run_id: "S-2", status: "error", effective_status: "error" })
      )
    ).toContainEqual({ action: "close", label: "Mark done" });
  });

  it("offers rename for worker and orchestrator sessions alike", async () => {
    const { contextMenuItems } = await import("./ContextMenuItemsService");

    for (const session_kind of ["reasoning", "worker"] as const) {
      expect(
        contextMenuItems(run({ run_id: "S-9", session_kind })).map(
          (item) => item.action
        )
      ).toContain("rename");
    }
  });

  it("hides Fork when the provider engine cannot fork", async () => {
    const { contextMenuItems } = await import("./ContextMenuItemsService");

    expect(
      contextMenuItems(run({ run_id: "S-1" }), false, { fork: false }).map(
        (item) => item.action
      )
    ).not.toContain("fork");
    expect(
      contextMenuItems(run({ run_id: "S-1" }), false, { fork: true }).map(
        (item) => item.action
      )
    ).toContain("fork");
  });

  it("only offers mark done for error/lost legacy workers", async () => {
    const { contextMenuItems } = await import("./ContextMenuItemsService");

    const failed = contextMenuItems(
      run({
        run_id: "W-2",
        kind: "worker",
        status: "error",
        effective_status: "error",
      })
    );
    expect(failed.map((item) => item.action)).toEqual(["open", "mark-done"]);

    const lost = contextMenuItems(
      run({
        run_id: "W-3",
        kind: "worker",
        status: "lost",
        effective_status: "lost",
      })
    );
    expect(lost.map((item) => item.action)).toEqual(["open", "mark-done"]);

    const done = contextMenuItems(
      run({ run_id: "W-4", kind: "worker", effective_status: "done" })
    );
    expect(done.map((item) => item.action)).toEqual(["open"]);
  });

  it("offers view diff for workers that ran on a branch", async () => {
    const { contextMenuItems } = await import("./ContextMenuItemsService");

    const onBranch = contextMenuItems(
      run({
        run_id: "W-5",
        kind: "worker",
        effective_status: "done",
        repo: "/workspace/demo-web",
        branch: "feat/S-00017",
      })
    );
    expect(onBranch.map((item) => item.action)).toEqual(["open", "view-diff"]);

    const noBranch = contextMenuItems(
      run({
        run_id: "W-6",
        kind: "worker",
        effective_status: "done",
        repo: "/workspace/x",
      })
    );
    expect(noBranch.map((item) => item.action)).toEqual(["open"]);
  });
});

describe("runContextAction", () => {
  it("maps rename, fork, close, delete and pin to the session contract endpoints", async () => {
    const { runContextAction } = await import("./ContextMenuItemsService");
    const session = run({ run_id: "S-1" });

    await runContextAction(session, "rename", "Renamed");
    expect(
      JSON.parse(requestCall("PATCH", "/api/sessions/S-1").body ?? "")
    ).toEqual({
      title: "Renamed",
    });

    await runContextAction(session, "fork");
    requestCall("POST", "/api/sessions/S-1/fork");

    await runContextAction(session, "close");
    requestCall("POST", "/api/sessions/S-1/close");

    await runContextAction(session, "delete");
    requestCall("DELETE", "/api/sessions/S-1");

    await runContextAction(session, "pin");
    expect(
      JSON.parse(requestCall("POST", "/api/sessions/S-1/pin").body ?? "")
    ).toEqual({
      pinned: true,
    });
  });

  it("maps mark-done to the run contract endpoint", async () => {
    const { runContextAction } = await import("./ContextMenuItemsService");
    const worker = run({
      run_id: "W-1",
      kind: "worker",
      effective_status: "lost",
    });

    await runContextAction(worker, "mark-done");
    requestCall("POST", "/api/runs/W-1/mark-done");
  });

  it("copies the session id", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("navigator", { clipboard: { writeText } });
    const { runContextAction } = await import("./ContextMenuItemsService");

    await runContextAction(run({ run_id: "S-9" }), "copy-id");
    expect(writeText).toHaveBeenLastCalledWith("S-9");
  });
});
