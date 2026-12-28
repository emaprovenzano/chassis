import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

function reply(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("memory api", () => {
  const fetchMock = vi.fn();

  beforeEach(() => {
    vi.resetModules();
    fetchMock.mockReset();
    fetchMock.mockImplementation((input: RequestInfo | URL) =>
      Promise.resolve(
        String(input).startsWith("/api/health")
          ? reply(200, {})
          : reply(200, [])
      )
    );
    vi.stubGlobal("fetch", fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  function lastCall(): [string, RequestInit] {
    const calls = fetchMock.mock.calls.filter(
      ([url]) => !String(url).startsWith("/api/health")
    );
    return calls[calls.length - 1] as [string, RequestInit];
  }

  it("builds the staging query string", async () => {
    const { fetchStagingNotes } = await import("./MemoryApi");
    await fetchStagingNotes();
    expect(lastCall()[0]).toBe("/api/memory/staging");
    await fetchStagingNotes({ status: "pending", limit: 20, before_id: 7 });
    expect(lastCall()[0]).toBe(
      "/api/memory/staging?status=pending&limit=20&before_id=7"
    );
  });

  it("POSTs the undo and returns the result", async () => {
    const { undoMemoryCommit } = await import("./MemoryApi");
    fetchMock.mockImplementation((input: RequestInfo | URL) =>
      Promise.resolve(
        String(input).startsWith("/api/health")
          ? reply(200, {})
          : reply(201, { sha: "new", reverted: "abc", files: ["memory/a.md"] })
      )
    );
    const result = await undoMemoryCommit("abc123");
    expect(result.sha).toBe("new");
    const [url, init] = lastCall();
    expect(url).toBe("/api/memory/history/abc123/undo");
    expect(init.method).toBe("POST");
  });

  it.each(["not_undoable", "already_reverted", "dirty", "conflict"])(
    "types the 409 %s error",
    async (code) => {
      const { undoMemoryCommit, undoErrorCode } = await import("./MemoryApi");
      fetchMock.mockImplementation((input: RequestInfo | URL) =>
        Promise.resolve(
          String(input).startsWith("/api/health")
            ? reply(200, {})
            : reply(409, { code, detail: "nope" })
        )
      );
      const error = await undoMemoryCommit("abc").catch(
        (cause: unknown) => cause
      );
      expect(undoErrorCode(error)).toBe(code);
    }
  );

  it("ignores non-409 or unknown codes", async () => {
    const { undoErrorCode } = await import("./MemoryApi");
    const { ApiError } = await import("./config/apiClient");
    expect(
      undoErrorCode(new ApiError(400, "bad", { code: "dirty" }))
    ).toBeNull();
    expect(
      undoErrorCode(new ApiError(409, "bad", { code: "other" }))
    ).toBeNull();
    expect(undoErrorCode(new Error("x"))).toBeNull();
  });
});
