// @vitest-environment jsdom
import {
  act,
  cleanup,
  fireEvent,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderShell } from "@/testing/renderRoute";
import { resetProjectId } from "@/services/RouteService";

class FakeSource {
  static all: FakeSource[] = [];
  listeners: Record<string, (e: MessageEvent) => void> = {};
  onopen: (() => void) | null = null;
  onerror: (() => void) | null = null;
  constructor() {
    FakeSource.all.push(this);
  }
  addEventListener(name: string, fn: (e: MessageEvent) => void) {
    this.listeners[name] = fn;
  }
  close() {}
  emit(name: string, data: unknown) {
    this.listeners[name]?.({ data: JSON.stringify(data) } as MessageEvent);
  }
}

function json(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    headers: { "Content-Type": "application/json" },
  });
}

let calls: string[];

beforeEach(() => {
  FakeSource.all = [];
  calls = [];
  window.localStorage.clear();
  window.history.pushState(null, "", "/");
  resetProjectId();
  vi.stubGlobal("EventSource", FakeSource);
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      calls.push(`${init?.method ?? "GET"} ${url}`);
      if (url === "/api/projects") return Promise.resolve(json([]));
      if (url === "/api/server/working")
        return Promise.resolve(
          json({ sessions: [{ id: "S-1", title: "Fix it", project: "p" }] })
        );
      return Promise.resolve(json({ status: "ok" }));
    })
  );
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

async function stream(): Promise<FakeSource> {
  await waitFor(() => expect(FakeSource.all.length).toBeGreaterThan(0));
  return FakeSource.all[0];
}

describe("stopping chassis", () => {
  it("shows the four fixed rows of the stop, then that chassis is off", async () => {
    renderShell();
    const source = await stream();
    expect(screen.queryByText("Shutting down…")).toBeNull();

    act(() =>
      source.emit("stopping", { phase: "cancelling", done: 0, total: 0 })
    );
    expect(screen.getByText("Shutting down…")).toBeTruthy();
    const rows = document.querySelectorAll(".stop-steps__row");
    expect(rows).toHaveLength(4);
    expect(screen.getByText("Extracting memory")).toBeTruthy();
    expect(screen.queryByText(/\{\{/)).toBeNull();
    expect(screen.getAllByLabelText("Waiting")).toHaveLength(3);
    expect(screen.getAllByRole("progressbar")).toHaveLength(1);
    const offBody = screen.getByText("You can close this window.");
    expect(offBody.style.visibility).toBe("hidden");

    act(() =>
      source.emit("stopping", { phase: "extracting", done: 2, total: 5 })
    );
    expect(screen.getByText("Extracting memory 2/5")).toBeTruthy();

    act(() => source.emit("stopping", { phase: "closing", done: 5, total: 5 }));
    expect(screen.getByText("Closing sessions")).toBeTruthy();
    const extractingRow = screen
      .getByText("Extracting memory")
      .closest(".stop-steps__row") as HTMLElement;
    expect(within(extractingRow).getByLabelText("Done")).toBeTruthy();
    expect(screen.getAllByLabelText("Done")).toHaveLength(2);

    act(() => source.onerror?.()); // the stream is lost: the server exited
    expect(screen.getByText("chassis is off")).toBeTruthy();
    expect(screen.getAllByLabelText("Done")).toHaveLength(4);
    expect(
      screen.getByText("You can close this window.").style.visibility
    ).toBe("visible");
    expect(document.body.textContent).not.toContain("{{");
  });

  it("shows No memory to extract only when nothing was extracted", async () => {
    renderShell();
    const source = await stream();

    act(() =>
      source.emit("stopping", { phase: "extracting", done: 0, total: 0 })
    );
    expect(screen.getByText("Extracting memory")).toBeTruthy();
    expect(screen.queryByText("No memory to extract")).toBeNull();

    act(() => source.emit("stopping", { phase: "closing", done: 0, total: 0 }));
    const row = screen
      .getByText("No memory to extract")
      .closest(".stop-steps__row") as HTMLElement;
    expect(within(row).getByLabelText("Done")).toBeTruthy();
  });

  it("opens the stop dialog when the chassis window asks to close, and the same stop confirms it", async () => {
    renderShell();
    await stream();
    const request = (window as unknown as Record<string, () => boolean>)
      .chassisCloseRequest;
    expect(typeof request).toBe("function");

    let answer = false;
    act(() => {
      answer = request();
    });
    expect(answer).toBe(true); // the page answers at once: no native fallback
    expect(await screen.findByText(/Fix it/)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByText(/Fix it/)).toBeNull();
    expect(calls).not.toContain("POST /api/server/shutdown?force=true");

    act(() => {
      request();
    });
    await screen.findByText(/Fix it/);
    fireEvent.click(screen.getByRole("button", { name: /Shut down|Spegni/ }));
    await waitFor(() =>
      expect(calls).toContain("POST /api/server/shutdown?force=true")
    );
  });
});
