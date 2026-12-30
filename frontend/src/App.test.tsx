// @vitest-environment jsdom
import { act } from "react";
import {
  cleanup,
  createEvent,
  fireEvent,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import { renderApp, renderRoutes } from "@/testing/renderRoute";
import App from "./App";
import pkg from "../package.json";
import { makeRun } from "@/testing/runs";
import { OPENCODE_LIVE_SUMMARY } from "@/testing/liveSummary";
import { EMPTY_CONTEXT_SCAN } from "@/testing/context";

function jsonResponse(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

const RUN: RunSummary = makeRun({
  run_id: "W-1",
  task: "S-00004a",
  kind: "worker",
  tier: "orchestrator",
  connection: "deepseek",
  model: "deepseek-v4-flash",
  cwd: "/workspace",
  status: "running",
  started_at: "2026-10-20T10:00:00Z",
  repo: null,
  branch: null,
  pid: 1,
  ended_at: null,
  parent: null,
  effective_status: "running",
  elapsed_s: 10,
  now: "Bash: uv run pytest -q",
  cost_usd: null,
  num_turns: null,
});

function stubApi(runs: RunSummary[]) {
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
            root: "/workspace",
            meta_dir: "/workspace/meta",
          })
        );
      }
      if (url.startsWith("/api/project")) {
        return Promise.resolve(
          jsonResponse({
            name: "chassis",
            root: "/workspace",
            meta_dir: "/workspace/meta",
          })
        );
      }
      if (url === "/api/me") {
        return Promise.resolve(jsonResponse({ name: "ada" }));
      }
      if (url === "/api/usage") {
        return Promise.resolve(jsonResponse({ connections: [] }));
      }
      if (url === "/api/runs") {
        return Promise.resolve(jsonResponse(runs));
      }
      return Promise.resolve(jsonResponse([]));
    })
  );
}

function stubFilesApi() {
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
            root: "/workspace",
            meta_dir: "/workspace/meta",
          })
        );
      }
      if (url.startsWith("/api/project")) {
        return Promise.resolve(
          jsonResponse({
            name: "chassis",
            root: "/workspace",
            meta_dir: "/workspace/meta",
          })
        );
      }
      if (url === "/api/me") {
        return Promise.resolve(jsonResponse({ name: "ada" }));
      }
      if (url === "/api/usage") {
        return Promise.resolve(jsonResponse({ connections: [] }));
      }
      if (url === "/api/runs") {
        return Promise.resolve(jsonResponse([]));
      }
      if (url.startsWith("/api/files/tree")) {
        return Promise.resolve(
          jsonResponse({
            path: "",
            entries: [{ name: "a.ts", path: "a.ts", type: "file", mtime: 0 }],
          })
        );
      }
      if (url.startsWith("/api/files/content")) {
        return Promise.resolve(
          jsonResponse({
            path: "a.ts",
            size: 16,
            mtime: 0,
            encoding: "utf-8",
            text: "hello from file",
            truncated: false,
            sha256: "x",
          })
        );
      }
      if (url.startsWith("/api/files/repos")) {
        return Promise.resolve(jsonResponse([]));
      }
      if (url.startsWith("/api/memory")) {
        return Promise.resolve(
          jsonResponse({ root: "/workspace/meta", files: [] })
        );
      }
      return Promise.resolve(jsonResponse([]));
    })
  );
}

beforeEach(() => {
  window.history.replaceState(null, "", "/");
  Object.defineProperty(document, "visibilityState", {
    configurable: true,
    value: "visible",
  });
  window.matchMedia = vi.fn().mockReturnValue({
    matches: false,
    media: "",
    onchange: null,
    addListener: vi.fn(),
    removeListener: vi.fn(),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    dispatchEvent: vi.fn(),
  }) as unknown as typeof window.matchMedia;
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Ctrl+K palette", () => {
  it("opens the palette, finds a run by task id and opens it", async () => {
    stubApi([RUN]);
    renderApp();

    const row = await screen.findByRole("option", { name: /S-00004a/ });
    expect(row.getAttribute("aria-selected")).toBe("false");

    fireEvent.keyDown(document, { key: "k", ctrlKey: true });

    const dialog = await screen.findByRole("dialog", { name: "Quick search" });
    const input = within(dialog).getByRole("combobox");
    fireEvent.change(input, { target: { value: "S-00004a" } });

    const options = await within(dialog).findAllByRole("option");
    expect(options).toHaveLength(1);

    fireEvent.keyDown(input, { key: "Enter" });

    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await waitFor(() => {
      const selected = screen
        .getAllByRole("option")
        .find((option) => option.textContent?.includes("S-00004a"));
      expect(selected?.getAttribute("aria-selected")).toBe("true");
    });
    expect(
      await screen.findByRole("heading", { name: "S-00004a" })
    ).toBeTruthy();
  });

  it("opens when the tab bar of the shell asks for it", async () => {
    stubApi([]);
    renderApp();

    window.dispatchEvent(
      new MessageEvent("message", {
        data: { chassis: true, t: "search" },
        origin: window.location.origin,
      })
    );
    const dialog = await screen.findByRole("dialog", { name: "Quick search" });
    fireEvent.keyDown(within(dialog).getByRole("combobox"), { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });
});

describe("file viewer and side panel", () => {
  it("starts with no side panel and no rail on the right", () => {
    stubFilesApi();
    const { container } = renderApp();

    expect(container.querySelector(".rp")).toBeNull();
    expect(
      screen.queryByRole("navigation", { name: "Right panel" })
    ).toBeNull();
  });

  it("opens a file in the side panel with the chat still in the center, and closing restores the center", async () => {
    stubFilesApi();
    const { container } = renderApp();

    fireEvent.click(screen.getByRole("tab", { name: /Files/ }));
    fireEvent.click(await screen.findByRole("treeitem", { name: /a\.ts/ }));

    expect(await screen.findByText("hello from file")).toBeTruthy();
    const panel = container.querySelector(".rp") as HTMLElement;
    expect(panel).not.toBeNull();
    expect(panel.querySelector(".rp-title")?.textContent).toContain("a.ts");
    expect(container.querySelector(".center")).not.toBeNull();
    expect(container.querySelector(".center .viewer")).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Close panel" }));
    expect(container.querySelector(".rp")).toBeNull();
    expect(container.querySelector(".center")).not.toBeNull();
  });
});

describe("mobile navigation", () => {
  it("switches panes from the bottom bar", () => {
    stubFilesApi();
    const { container } = renderApp();
    const shell = container.querySelector(".app-shell")!;
    const nav = within(screen.getByRole("navigation", { name: "Panes" }));

    // the page itself is the base: the project home opens on the new-session form, not on Browse
    expect(shell.getAttribute("data-v")).toBe("main");
    fireEvent.click(nav.getByRole("button", { name: "Browse" }));
    expect(shell.getAttribute("data-v")).toBe("list");
    // a second tap on the open drawer closes it
    fireEvent.click(nav.getByRole("button", { name: "Browse" }));
    expect(shell.getAttribute("data-v")).toBe("main");
  });

  it("returns to the file list, not the chat, when closing a file", async () => {
    stubFilesApi();
    const { container } = renderApp();
    const shell = container.querySelector(".app-shell")!;

    fireEvent.click(screen.getByRole("tab", { name: /Files/ }));
    fireEvent.click(await screen.findByRole("treeitem", { name: /a\.ts/ }));
    await screen.findByText("hello from file");
    expect(shell.getAttribute("data-v")).toBe("main");

    fireEvent.click(screen.getByRole("button", { name: "Close panel" }));
    expect(shell.getAttribute("data-v")).toBe("list");
    expect(
      screen.getByRole("tab", { name: /Files/ }).getAttribute("aria-selected")
    ).toBe("true");
  });
});

describe("settings navigation", () => {
  it("opens Settings from the sidebar footer", () => {
    stubFilesApi();
    renderApp();
    fireEvent.click(screen.getByRole("button", { name: "Settings" }));
    expect(screen.getByRole("dialog", { name: "Settings" })).toBeTruthy();
  });
});

describe("recap navigation", () => {
  it("offers a way back to the recap after opening a sub-shell from it", async () => {
    const sub: RunSummary = {
      ...RUN,
      run_id: "W-2",
      task: "S-00004b",
      tier: "subshell",
      parent: "W-1",
    };
    stubApi([RUN, sub]);
    const { container } = renderApp();

    fireEvent.click(await screen.findByRole("button", { name: "All →" }));
    fireEvent.click(screen.getByRole("button", { name: "Expand S-00004a" }));
    fireEvent.click(await screen.findByText("S-00004b"));

    fireEvent.click(
      await screen.findByRole("button", { name: "Back to recap" })
    );
    expect(await screen.findByRole("heading", { name: "Recap" })).toBeTruthy();
    expect(container.querySelector(".recap-view")).not.toBeNull();
  });

  it("shows chassis and the version from package.json in Settings, not in the sidebar footer", () => {
    stubFilesApi();
    const { container } = renderApp();
    expect(container.querySelector(".sbf-version")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Settings" }));
    fireEvent.click(
      within(
        screen.getByRole("navigation", { name: "Settings sections" })
      ).getByRole("button", {
        name: "System",
      })
    );
    expect(screen.getAllByText(`chassis v${pkg.version}`)).toHaveLength(1);
  });
});

describe("recap", () => {
  it("opens an orchestrator from the recap (All) with no side panel", async () => {
    stubApi([RUN]);
    const { container } = renderApp();

    fireEvent.click(await screen.findByRole("button", { name: "All →" }));
    expect(await screen.findByRole("heading", { name: "Recap" })).toBeTruthy();

    fireEvent.click(container.querySelector(".recap-open") as HTMLElement);
    expect(
      await screen.findByRole("heading", { name: "S-00004a" })
    ).toBeTruthy();
    expect(container.querySelector(".rp")).toBeNull();
  });
});

describe("URL state", () => {
  it("opens the run named in the hash and restores it after a reload", async () => {
    window.history.replaceState(null, "", "/s/W-1");
    stubApi([RUN]);
    renderApp();

    expect(
      await screen.findByRole("heading", { name: "S-00004a" })
    ).toBeTruthy();
    expect(window.location.pathname + window.location.search).toBe("/s/W-1");
  });

  it("writes the selected run into the hash and goes back with the browser", async () => {
    stubApi([RUN]);
    renderApp();

    expect(window.location.pathname + window.location.search).toBe("/");
    fireEvent.click(await screen.findByRole("option", { name: /S-00004a/ }));
    await waitFor(() =>
      expect(window.location.pathname + window.location.search).toBe("/s/W-1")
    );

    window.history.back();
    await waitFor(() =>
      expect(window.location.pathname + window.location.search).toBe("/")
    );
    await waitFor(() =>
      expect(screen.queryByRole("heading", { name: "S-00004a" })).toBeNull()
    );
  });

  it("opens the files tab and the file named in the hash", async () => {
    window.history.replaceState(null, "", "/file/a.ts?tab=files");
    stubFilesApi();
    renderApp();

    expect(await screen.findByText("hello from file")).toBeTruthy();
    expect(window.location.pathname + window.location.search).toBe(
      "/file/a.ts?tab=files"
    );
  });
});

describe("idle home", () => {
  it("shows the new session form when nothing is open and again after New session", async () => {
    stubApi([RUN]);
    renderApp();

    expect(
      await screen.findByRole("heading", { name: /Hi ada/, level: 1 })
    ).toBeTruthy();
    expect(screen.queryByText("No session selected")).toBeNull();

    fireEvent.click(await screen.findByRole("option", { name: /S-00004a/ }));
    await waitFor(() => expect(screen.queryByLabelText("Message")).toBeNull());

    fireEvent.click(screen.getByRole("button", { name: /New session/ }));
    expect(
      await screen.findByRole("region", { name: "New session" })
    ).toBeTruthy();
    await waitFor(() =>
      expect(window.location.pathname + window.location.search).toBe("/")
    );
  });

  it("says so when the session named in the URL does not exist", async () => {
    window.history.replaceState(null, "", "/s/gone");
    stubApi([RUN]);
    renderApp();

    expect(await screen.findByText("Session not found")).toBeTruthy();
  });
});

describe("reload restores the open session", () => {
  function stubSlowRuns(gate: Promise<void>) {
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input);
        if (url === "/api/context/scan") {
          return Promise.resolve(jsonResponse(EMPTY_CONTEXT_SCAN));
        }
        if (url.startsWith("/api/health")) {
          return Promise.resolve(jsonResponse({ status: "ok" }));
        }
        if (url.startsWith("/api/project")) {
          return Promise.resolve(jsonResponse({ name: "chassis", repos: [] }));
        }
        if (url === "/api/me")
          return Promise.resolve(jsonResponse({ name: "ada" }));
        if (url === "/api/usage")
          return Promise.resolve(jsonResponse({ connections: [] }));
        if (url === "/api/runs") {
          return gate.then(() => jsonResponse([RUN]));
        }
        return Promise.resolve(jsonResponse([]));
      })
    );
  }

  it("shows the loading state, never the new-session form, until the list answers", async () => {
    window.history.replaceState(null, "", "/s/W-1");
    let release!: () => void;
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    stubSlowRuns(gate);
    renderApp();

    expect(screen.queryByLabelText("New session")).toBeNull();
    expect(screen.queryByRole("status", { name: "Loading…" })).toBeTruthy();
    expect(window.location.pathname + window.location.search).toBe("/s/W-1");

    release();

    expect(
      await screen.findByRole("heading", { name: "S-00004a" })
    ).toBeTruthy();
    expect(screen.queryByLabelText("New session")).toBeNull();
    expect(window.location.pathname + window.location.search).toBe("/s/W-1");
  });
});

describe("session card and the live summary", () => {
  class FakeSocket {
    static all: FakeSocket[] = [];
    readonly url: string;
    onopen: (() => void) | null = null;
    onmessage: ((event: MessageEvent) => void) | null = null;
    onerror: (() => void) | null = null;
    onclose: (() => void) | null = null;

    constructor(url: string) {
      this.url = url;
      FakeSocket.all.push(this);
    }

    close(): void {
      this.onclose?.();
    }

    emit(message: unknown): void {
      this.onmessage?.({ data: JSON.stringify(message) } as MessageEvent);
    }
  }

  function stubSession(run: RunSummary) {
    FakeSocket.all = [];
    vi.stubGlobal("WebSocket", FakeSocket);
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input);
        if (url === "/api/context/scan") {
          return Promise.resolve(jsonResponse(EMPTY_CONTEXT_SCAN));
        }
        if (url.startsWith("/api/health")) {
          return Promise.resolve(jsonResponse({ status: "ok" }));
        }
        if (url.startsWith("/api/project")) {
          return Promise.resolve(
            jsonResponse({
              name: "shop",
              root: "/home/you/projects/shop",
              meta_dir: "/home/you/projects/shop/.chassis",
            })
          );
        }
        if (url === "/api/me") {
          return Promise.resolve(jsonResponse({ name: "ada" }));
        }
        if (url === "/api/usage") {
          return Promise.resolve(jsonResponse({ connections: [] }));
        }
        if (url === "/api/runs") {
          return Promise.resolve(jsonResponse([run]));
        }
        if (url.includes("/history")) {
          return Promise.resolve(
            jsonResponse({ events: [], next_cursor: null, total_messages: 0 })
          );
        }
        return Promise.resolve(jsonResponse([]));
      })
    );
  }

  it("puts the two subagents' check in the card when their live summary says done", async () => {
    const running: RunSummary = {
      ...OPENCODE_LIVE_SUMMARY,
      status: "running",
      effective_status: "running",
      subagents: (OPENCODE_LIVE_SUMMARY.subagents ?? []).map((agent) => ({
        ...agent,
        status: "running" as const,
        ended_at: null,
      })),
    };
    stubSession(running);
    window.history.replaceState(null, "", `/s/${running.run_id}`);
    window.matchMedia = vi.fn((query: string) => ({
      matches: query.includes("min-width: 1300px"),
      media: "",
      onchange: null,
      addListener: vi.fn(),
      removeListener: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })) as unknown as typeof window.matchMedia;
    renderApp();

    expect(
      await screen.findByRole("heading", {
        name: "Count the files of src/main and src/test with two subagents",
      })
    ).toBeTruthy();
    // The card (re)mounted with the session; count the rows, never a captured node.
    const statuses = (name: string) =>
      document.querySelectorAll(`.session-card__status.is-${name}`).length;
    await waitFor(() => expect(statuses("running")).toBe(2));

    let session: FakeSocket | null = null;
    await waitFor(() => {
      session =
        FakeSocket.all.find((socket) => socket.url.includes("/ws/sessions/")) ??
        null;
      expect(session).not.toBeNull();
    });
    act(() =>
      session?.emit({ type: "summary", summary: OPENCODE_LIVE_SUMMARY })
    );

    await waitFor(() => {
      expect(statuses("running")).toBe(0);
      expect(statuses("done")).toBe(2);
    });
  });
});

describe("file drops outside a composer", () => {
  it("keeps a dropped file on the page and lets dragged text through", () => {
    renderRoutes([
      {
        path: "/",
        element: <App />,
        children: [{ index: true, element: <div>home</div> }],
      },
    ]);

    const fileEvent = createEvent.drop(document.body, {
      dataTransfer: {
        types: ["Files"],
        files: [new File(["a"], "a.txt", { type: "text/plain" })],
        items: [],
      },
    });
    fireEvent(document.body, fileEvent);
    expect(fileEvent.defaultPrevented).toBe(true);

    const textEvent = createEvent.drop(document.body, {
      dataTransfer: {
        types: ["text/plain"],
        files: [],
        items: [{ kind: "string", type: "text/plain" }],
      },
    });
    fireEvent(document.body, textEvent);
    expect(textEvent.defaultPrevented).toBe(false);
  });
});
