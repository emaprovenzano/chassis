// @vitest-environment jsdom
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type {
  ConnectionInfo,
  UsageResponse,
} from "@/globals/ts/types/ResInterfaces";
import UsageFooter from "./UsageFooter";
import UsagePanel from "@/components/globals/usagePanel/UsagePanel";
import {
  buildUsageBlocks,
  summaryOf,
  summaryRow,
} from "@/services/UsageService";
import {
  USAGE_DANGER_PCT,
  USAGE_REFRESH_MS,
  USAGE_REFRESH_TRIES,
  USAGE_WARN_PCT,
  formatTimeToReset,
  meterTone,
} from "@/services/UsageService";

const CLAUDE: ConnectionInfo = {
  id: "claude-pro",
  label: "Claude Max",
  harness: "claude-code",
  harness_label: "Claude Code",
  models: ["opus"],
  available: true,
  reason: null,
};

const DEEPSEEK: ConnectionInfo = {
  id: "deepseek",
  label: "DeepSeek",
  harness: "claude-code",
  harness_label: "Claude Code",
  models: ["deepseek-v4-flash"],
  available: true,
  reason: null,
};

const ANTIGRAVITY: ConnectionInfo = {
  id: "antigravity",
  label: "Antigravity",
  harness: "antigravity",
  harness_label: "Antigravity",
  models: ["gemini-3-pro"],
  available: true,
  reason: null,
};

function jsonResponse(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

function stubUsage(usage: UsageResponse) {
  const fetchMock = vi.fn((input: RequestInfo | URL) => {
    const url = String(input);
    if (url.startsWith("/api/health")) {
      return Promise.resolve(
        jsonResponse({
          status: "ok",
          root: "/workspace",
          meta_dir: "/workspace/meta",
        })
      );
    }
    if (url === "/api/usage") {
      return Promise.resolve(jsonResponse(usage));
    }
    return Promise.resolve(jsonResponse({}));
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

const NAV = {
  onOpenChannels: vi.fn(),
  onOpenMemory: vi.fn(),
  onOpenSettings: vi.fn(),
};

const inMinutes = (minutes: number) =>
  new Date(Date.now() + minutes * 60_000).toISOString();

beforeEach(() => {
  vi.resetModules();
  window.localStorage.clear();
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("formatTimeToReset", () => {
  const now = Date.parse("2026-10-20T10:00:00Z");

  it("formats hours/minutes, days and elapsed windows", () => {
    expect(formatTimeToReset("2026-10-20T12:14:00Z", now)).toBe("2h 14m");
    expect(formatTimeToReset("2026-10-21T16:00:00Z", now)).toBe("1d 6h");
    expect(formatTimeToReset("2026-10-20T10:42:00Z", now)).toBe("42m");
    expect(formatTimeToReset("2026-10-20T09:00:00Z", now)).toBe("now");
    expect(formatTimeToReset("not-a-date", now)).toBeNull();
    expect(formatTimeToReset(null, now)).toBeNull();
  });
});

describe("meterTone", () => {
  it("warns at 60% and turns danger at 85%", () => {
    expect(meterTone(USAGE_WARN_PCT - 1)).toBe("accent");
    expect(meterTone(USAGE_WARN_PCT)).toBe("warn");
    expect(meterTone(USAGE_DANGER_PCT - 1)).toBe("warn");
    expect(meterTone(USAGE_DANGER_PCT)).toBe("danger");
    expect(meterTone(100)).toBe("danger");
  });
});

describe("UsageFooter", () => {
  const windows = {
    connections: [
      {
        connection: "claude-pro",
        kind: "windows" as const,
        windows: [
          { name: "5h", used_percentage: 38, resets_at: inMinutes(134) },
          { name: "week", used_percentage: 61, resets_at: inMinutes(30 * 60) },
        ],
        updated_at: new Date().toISOString(),
        source: "statusline-cache",
      },
    ],
  };

  const both = {
    connections: [
      windows.connections[0],
      {
        connection: "antigravity",
        label: "Antigravity",
        kind: "windows" as const,
        windows: [
          { name: "5h", used_percentage: 2, resets_at: inMinutes(60) },
          {
            name: "week",
            used_percentage: 7,
            resets_at: inMinutes(2 * 24 * 60),
          },
          { name: "other-5h", used_percentage: 0, resets_at: "" },
          { name: "other-week", used_percentage: 0, resets_at: "" },
        ],
        updated_at: new Date().toISOString(),
        source: "antigravity-quota",
      },
    ],
  };

  it("is one line with the session's figure and opens the Usage section of Settings", async () => {
    stubUsage(windows);
    const onOpen = vi.fn();
    const { container } = render(
      <UsageFooter
        connections={[CLAUDE]}
        activeConnection={CLAUDE.id}
        onOpen={onOpen}
        {...NAV}
      />
    );
    await waitFor(() =>
      expect(container.querySelector(".sbf-sum")?.textContent).toBe("38%")
    );

    expect(container.querySelector(".ur")).toBeNull(); // no figures inside the sidebar
    // the figure alone is visible; the button says whose it is
    fireEvent.click(
      screen.getByRole("button", { name: "Open usage: Claude Max · 5h 38%" })
    );
    expect(onOpen).toHaveBeenCalledTimes(1);
  });

  it("fills the ring with the used percentage, in the tone of the meter, and lists the figures in the tooltip", async () => {
    stubUsage(windows);
    const { container } = render(
      <UsageFooter
        connections={[CLAUDE]}
        activeConnection={CLAUDE.id}
        onOpen={vi.fn()}
        {...NAV}
      />
    );
    await waitFor(() =>
      expect(container.querySelector(".sbf-ring__fill")).not.toBeNull()
    );
    const fill = container.querySelector(".sbf-ring__fill");
    const length = 2 * Math.PI * 6.5;
    expect(Number(fill?.getAttribute("stroke-dashoffset"))).toBeCloseTo(
      length * (1 - 0.38)
    );
    expect(
      container.querySelector(".sbf-ring")?.getAttribute("data-tone")
    ).toBe("accent");
    const tip = screen.getAllByRole("tooltip", { hidden: true })[0];
    expect(tip.textContent).toContain("Claude Max");
    expect(tip.textContent).toContain("5h 38% · 2h 14m");
    expect(tip.textContent).toContain("Week 61%");
  });

  it("renders each windows block under its own key", async () => {
    const consoleError = vi
      .spyOn(console, "error")
      .mockImplementation(() => undefined);
    try {
      stubUsage(both);
      const { container } = render(
        <UsageFooter
          connections={[CLAUDE, ANTIGRAVITY]}
          activeConnection={CLAUDE.id}
          onOpen={vi.fn()}
          {...NAV}
        />
      );
      await waitFor(() =>
        expect(container.querySelector(".sbf-sum")?.textContent).toBe("38%")
      );
      expect(
        consoleError.mock.calls.some((args) =>
          String(args[0]).includes("same key")
        )
      ).toBe(false);
    } finally {
      consoleError.mockRestore();
    }
  });

  it("shows every connection with windows and the selected connection's own figure", async () => {
    stubUsage(both);
    const { container } = render(
      <UsageFooter
        connections={[CLAUDE, ANTIGRAVITY]}
        activeConnection="antigravity"
        onOpen={vi.fn()}
        {...NAV}
      />
    );
    await waitFor(() =>
      expect(container.querySelector(".sbf-sum")?.textContent).toBe("2%")
    );

    const tip = screen.getAllByRole("tooltip", { hidden: true })[0];
    expect(tip.textContent).toContain("Claude Max");
    expect(tip.textContent).toContain("Antigravity");
    expect(tip.textContent).toContain("Claude/GPT 5h");
  });

  it("is an empty ring with no session open, every figure in the tooltip, and the session's own as soon as one starts", async () => {
    const fetchMock = stubUsage(both);
    const footer = (active: string | null, busy: boolean) => (
      <UsageFooter
        connections={[CLAUDE, ANTIGRAVITY]}
        activeConnection={active}
        busy={busy}
        onOpen={vi.fn()}
        {...NAV}
      />
    );
    const { container, rerender } = render(footer(null, false));
    const tip = screen.getAllByRole("tooltip", { hidden: true })[0];
    await waitFor(() => expect(tip.textContent).toContain("Claude Max"));
    expect(tip.textContent).toContain("Antigravity");
    expect(container.querySelector(".sbf-sum")).toBeNull();
    expect(container.querySelector(".sbf-ring__fill")).toBeNull();
    const usageCalls = () =>
      fetchMock.mock.calls.filter(([url]) => String(url) === "/api/usage")
        .length;
    const before = usageCalls();

    rerender(footer("antigravity", false));
    expect(container.querySelector(".sbf-sum")?.textContent).toBe("2%");
    await waitFor(() => expect(usageCalls()).toBe(before + 1));

    // a turn that starts, then ends, reads again without waiting for the minute
    rerender(footer("antigravity", true));
    await waitFor(() => expect(usageCalls()).toBe(before + 2));
    rerender(footer("antigravity", false));
    await waitFor(() => expect(usageCalls()).toBe(before + 3));
  });

  it("leaves the ring empty for a balance", async () => {
    stubUsage({
      connections: [
        {
          connection: "deepseek",
          kind: "balance",
          balance_usd: 3,
          currency: "USD",
        },
      ],
    });
    const { container } = render(
      <UsageFooter
        connections={[DEEPSEEK]}
        activeConnection="deepseek"
        onOpen={vi.fn()}
        {...NAV}
      />
    );
    await waitFor(() =>
      expect(container.querySelector(".sbf-sum")?.textContent).toBe("$3.00")
    );
    expect(container.querySelector(".sbf-ring__fill")).toBeNull();
  });

  it("shows only the empty ring and says there are no data when no connection reports usage", async () => {
    stubUsage({ connections: [] });
    const { container } = render(
      <UsageFooter
        connections={[CLAUDE]}
        activeConnection={CLAUDE.id}
        onOpen={vi.fn()}
        {...NAV}
      />
    );
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(container.querySelector(".sbf-sum")).toBeNull();
    expect(container.querySelector(".sbf-ring__fill")).toBeNull();
    expect(
      screen.getAllByRole("tooltip", { hidden: true })[0].textContent
    ).toBe("No usage data");
  });

  it("has Channels, Memory (with its count) and Settings as icon buttons, in that order", () => {
    stubUsage({ connections: [] });
    const openChannels = vi.fn();
    const openMemory = vi.fn();
    const openSettings = vi.fn();
    const { container } = render(
      <UsageFooter
        onOpen={vi.fn()}
        proposals={3}
        onOpenChannels={openChannels}
        onOpenMemory={openMemory}
        onOpenSettings={openSettings}
      />
    );
    expect(
      Array.from(container.querySelectorAll(".sbf-actions .icon-button")).map(
        (button) => button.getAttribute("aria-label")
      )
    ).toEqual(["Channels", "Memory", "Settings"]);
    fireEvent.click(screen.getByRole("button", { name: "Channels" }));
    fireEvent.click(screen.getByRole("button", { name: "Memory" }));
    fireEvent.click(screen.getByRole("button", { name: "Settings" }));
    expect(openChannels).toHaveBeenCalledTimes(1);
    expect(openMemory).toHaveBeenCalledTimes(1);
    expect(openSettings).toHaveBeenCalledTimes(1);
    expect(screen.getByLabelText("3 proposals for your memory")).toBeTruthy();
  });

  it("shows the count of paused channels and hides it at zero", () => {
    stubUsage({ connections: [] });
    const { container, rerender } = render(
      <UsageFooter onOpen={vi.fn()} pausedChannels={2} {...NAV} />
    );
    expect(container.querySelector(".rail-badge")?.textContent).toBe("2");
    expect(screen.getByLabelText("2 paused channels")).toBeTruthy();

    rerender(<UsageFooter onOpen={vi.fn()} pausedChannels={0} {...NAV} />);
    expect(container.querySelector(".rail-badge")).toBeNull();
  });

  it("shows the figures saved in the browser at once, as last known, and overwrites them when live", async () => {
    window.localStorage.setItem("chassis.usage.last", JSON.stringify(windows));
    let release: (value: Response) => void = () => undefined;
    vi.stubGlobal(
      "fetch",
      vi.fn(() => new Promise<Response>((resolve) => (release = resolve)))
    );
    const { container } = render(<UsagePanel connections={[CLAUDE]} />);

    expect(container.querySelector(".ur")?.classList.contains("stale")).toBe(
      true
    );

    const fresh = {
      connections: [
        {
          ...windows.connections[0],
          windows: [
            { ...windows.connections[0].windows[0], used_percentage: 77 },
          ],
        },
      ],
    };
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    release(jsonResponse(fresh));
    await waitFor(() =>
      expect(container.querySelector(".ur .v")?.textContent).toContain("77%")
    );
    expect(container.querySelector(".ur")?.classList.contains("stale")).toBe(
      false
    );
    expect(
      JSON.parse(window.localStorage.getItem("chassis.usage.last") ?? "{}")
        .connections[0].windows[0].used_percentage
    ).toBe(77);
  });

  it("shows a refreshing answer at once, asks again after a second, and shows the new figure", async () => {
    vi.useFakeTimers();
    const updated = {
      connections: [
        {
          ...windows.connections[0],
          windows: [
            { ...windows.connections[0].windows[0], used_percentage: 77 },
            windows.connections[0].windows[1],
          ],
        },
      ],
    };
    const answers: UsageResponse[] = [
      { ...windows, refreshing: true },
      { ...updated, refreshing: false },
    ];
    let usageCalls = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input);
        if (url.startsWith("/api/health")) {
          return Promise.resolve(jsonResponse({ status: "ok" }));
        }
        if (url === "/api/usage") {
          const answer = answers[Math.min(usageCalls, answers.length - 1)];
          usageCalls += 1;
          return Promise.resolve(jsonResponse(answer));
        }
        return Promise.resolve(jsonResponse({}));
      })
    );
    const { container } = render(
      <UsageFooter
        connections={[CLAUDE]}
        activeConnection={CLAUDE.id}
        onOpen={vi.fn()}
        {...NAV}
      />
    );

    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(container.querySelector(".sbf-sum")?.textContent).toBe("38%");
    expect(usageCalls).toBe(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(USAGE_REFRESH_MS);
    });
    expect(usageCalls).toBe(2);
    expect(container.querySelector(".sbf-sum")?.textContent).toBe("77%");

    await act(async () => {
      await vi.advanceTimersByTimeAsync(USAGE_REFRESH_MS * 5);
    });
    expect(usageCalls).toBe(2);
  });

  it("makes no further request when the answer is not refreshing", async () => {
    vi.useFakeTimers();
    let usageCalls = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input);
        if (url.startsWith("/api/health")) {
          return Promise.resolve(jsonResponse({ status: "ok" }));
        }
        if (url === "/api/usage") {
          usageCalls += 1;
          return Promise.resolve(jsonResponse(windows));
        }
        return Promise.resolve(jsonResponse({}));
      })
    );
    render(
      <UsageFooter
        connections={[CLAUDE]}
        activeConnection={CLAUDE.id}
        onOpen={vi.fn()}
        {...NAV}
      />
    );

    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(usageCalls).toBe(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(USAGE_REFRESH_MS * 5);
    });
    expect(usageCalls).toBe(1);
  });

  it("stops the refresh series on unmount", async () => {
    vi.useFakeTimers();
    let usageCalls = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input);
        if (url.startsWith("/api/health")) {
          return Promise.resolve(jsonResponse({ status: "ok" }));
        }
        if (url === "/api/usage") {
          usageCalls += 1;
          return Promise.resolve(
            jsonResponse({ ...windows, refreshing: true })
          );
        }
        return Promise.resolve(jsonResponse({}));
      })
    );
    const { unmount } = render(
      <UsageFooter
        connections={[CLAUDE]}
        activeConnection={CLAUDE.id}
        onOpen={vi.fn()}
        {...NAV}
      />
    );

    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(usageCalls).toBe(1);

    unmount();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(USAGE_REFRESH_MS * 5);
    });
    expect(usageCalls).toBe(1);
  });

  it("stops asking after USAGE_REFRESH_TRIES retries", async () => {
    vi.useFakeTimers();
    let usageCalls = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input);
        if (url.startsWith("/api/health")) {
          return Promise.resolve(jsonResponse({ status: "ok" }));
        }
        if (url === "/api/usage") {
          usageCalls += 1;
          return Promise.resolve(
            jsonResponse({ ...windows, refreshing: true })
          );
        }
        return Promise.resolve(jsonResponse({}));
      })
    );
    render(
      <UsageFooter
        connections={[CLAUDE]}
        activeConnection={CLAUDE.id}
        onOpen={vi.fn()}
        {...NAV}
      />
    );

    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    for (let i = 0; i < USAGE_REFRESH_TRIES + 1; i += 1) {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(USAGE_REFRESH_MS);
      });
    }
    expect(usageCalls).toBe(USAGE_REFRESH_TRIES + 1);
  });
});

describe("Usage section", () => {
  it("renders plan windows and the DeepSeek balance from /api/usage", async () => {
    stubUsage({
      connections: [
        {
          connection: "claude-pro",
          kind: "windows",
          windows: [
            { name: "5h", used_percentage: 38, resets_at: inMinutes(134) },
            {
              name: "week",
              used_percentage: 61,
              resets_at: inMinutes(30 * 60),
            },
          ],
          updated_at: new Date().toISOString(),
          source: "statusline-cache",
        },
        {
          connection: "deepseek",
          kind: "balance",
          balance_usd: 1.09,
          currency: "USD",
          updated_at: new Date().toISOString(),
          source: "deepseek-api",
        },
      ],
    });

    render(<UsagePanel connections={[CLAUDE, DEEPSEEK]} />);

    expect(await screen.findByText("Claude Max")).toBeTruthy();
    expect(screen.getByText("DeepSeek")).toBeTruthy();
    expect(screen.getByText("$1.09 left")).toBeTruthy();

    const fiveHour = screen.getByText("5h").closest(".ur");
    expect(fiveHour?.querySelector(".v")?.textContent).toContain("38%");
    expect(fiveHour?.querySelector(".v")?.textContent).toContain("2h 14m");
    expect(
      (fiveHour?.querySelector(".meter b") as HTMLElement).style.width
    ).toBe("38%");

    const week = screen.getByText("Week").closest(".ur");
    expect(week?.querySelector(".v")?.textContent).toContain("61%");
    expect(week?.querySelector(".meter b")?.className).toBe("warn");

    // Balance has no known maximum: a figure with its name, no meter.
    const balance = screen
      .getByText("Balance", { selector: ".usage-stat *" })
      .closest(".usage-stat");
    expect(balance?.textContent).toContain("$1.09 left");
    expect(balance?.querySelector(".meter")).toBeNull();
  });

  it("applies the danger tone from 85%", async () => {
    stubUsage({
      connections: [
        {
          connection: "claude-pro",
          kind: "windows",
          windows: [
            { name: "5h", used_percentage: 85, resets_at: inMinutes(60) },
            { name: "week", used_percentage: 30, resets_at: inMinutes(600) },
          ],
        },
      ],
    });

    render(<UsagePanel connections={[CLAUDE]} />);
    await screen.findByText("Claude Max");

    const fiveHour = screen.getByText("5h").closest(".ur");
    expect(fiveHour?.querySelector(".meter b")?.className).toBe("danger");
  });

  it("says no connection reports usage when the endpoint returns no connections", async () => {
    stubUsage({ connections: [] });

    render(<UsagePanel />);

    expect(
      await screen.findByText("No connection reports usage data.")
    ).toBeTruthy();
    expect(screen.queryByText("no data")).toBeNull();
  });

  it("shows only the blocks of the connections the backend sent, a configured one without a value keeps its no-data row", async () => {
    stubUsage({
      connections: [
        { connection: "deepseek", kind: "balance", balance_usd: null },
      ],
    });

    render(<UsagePanel connections={[DEEPSEEK]} />);

    expect(await screen.findByText("DeepSeek")).toBeTruthy();
    expect(screen.getAllByText("No data")).toHaveLength(1);
    expect(screen.queryByText("5h")).toBeNull();
  });

  it("titles a block with the label the backend sent", async () => {
    stubUsage({
      connections: [
        {
          connection: "deepseek",
          label: "My gateway",
          kind: "balance",
          balance_usd: 2,
          currency: "USD",
        },
      ],
    });

    render(<UsagePanel connections={[DEEPSEEK]} />);

    expect(await screen.findByText("My gateway")).toBeTruthy();
  });

  it("marks a stale provider block as muted", async () => {
    stubUsage({
      connections: [
        {
          connection: "deepseek",
          kind: "balance",
          balance_usd: 0.8,
          currency: "USD",
          stale: true,
        },
      ],
    });

    render(<UsagePanel connections={[DEEPSEEK]} />);

    expect(await screen.findByText("$0.80 left")).toBeTruthy();
    const balance = screen
      .getByText("Balance", { selector: ".usage-stat *" })
      .closest(".usage-stat");
    expect(balance?.className).toContain("stale");
    expect(screen.getByTitle("Last known value")).toBeTruthy();
  });
});

describe("collapsed summary follows the open session", () => {
  const blocks = [
    {
      id: "windows" as const,
      connection: "claude-pro",
      title: "Claude",
      stale: false,
      rows: [{ label: "5h", meter: null, value: "62%" }],
    },
    {
      id: "balance" as const,
      connection: "deepseek",
      title: "DeepSeek",
      stale: false,
      rows: [
        { label: "Balance", meter: null, value: "$3.00 left", short: "$3.00" },
      ],
    },
  ];

  it("shows nothing without a session, else the figure of its connection", () => {
    expect(summaryRow(blocks)).toBeNull();
    expect(summaryOf(blocks)).toBe("—");
    expect(summaryOf(blocks, "claude-pro")).toBe("Claude · 5h 62%");
    expect(summaryOf(blocks, "deepseek")).toBe("DeepSeek · Balance $3.00");
  });

  it("names the connection and window in words, shows only the figure", () => {
    expect(summaryRow(blocks, "claude-pro")?.text).toBe("62%");
    expect(summaryRow(blocks, "deepseek")?.text).toBe("$3.00");
  });

  it("an open session on a stats connection shows no text and never another provider's figure", () => {
    const stats = {
      id: "stats" as const,
      connection: "opencode",
      title: "OpenCode",
      stale: false,
      rows: [{ label: "Sessions", meter: null, value: "4" }],
    };
    const all = [...blocks, stats];
    expect(summaryRow(all, "opencode")).toMatchObject({
      text: null,
      meter: null,
    });
    expect(summaryOf(all, "opencode")).toBe("OpenCode");
    // no session, or a connection without a block: nothing, not another provider's number
    expect(summaryRow(all, null)).toBeNull();
    expect(summaryRow(all, "other")).toBeNull();
    // the session's connection has a block with no figure: nothing, not Claude's number
    const none = {
      ...blocks[1],
      rows: [{ label: "Balance", meter: null, value: null }],
    };
    expect(summaryRow([blocks[0], none], "deepseek")).toBeNull();
  });

  it("a plan with windows always shows 5h, and a dash once its reset has passed", () => {
    const week = { label: "week", meter: null, value: "40%" };
    const noFiveHour = [
      { ...blocks[0], rows: [{ label: "5h", meter: null, value: null }, week] },
    ];
    expect(summaryRow(noFiveHour, "claude-pro")).toBeNull();
    const expired = [
      {
        ...blocks[0],
        rows: [
          {
            label: "5h",
            meter: { pct: 62, tone: "accent" as const },
            value: "62%",
            expired: true,
          },
          week,
        ],
      },
    ];
    expect(summaryRow(expired, "claude-pro")).toMatchObject({
      text: "—",
      meter: null,
    });
    expect(summaryOf(expired, "claude-pro")).toBe("Claude · 5h —");
  });

  it("marks a window whose reset time has passed", () => {
    const now = Date.parse("2026-11-18T12:00:00Z");
    const usage = {
      connections: [
        {
          connection: "claude-pro",
          kind: "windows",
          label: "Claude",
          windows: [
            {
              name: "5h",
              used_percentage: 62,
              resets_at: "2026-11-18T11:59:00Z",
            },
            {
              name: "week",
              used_percentage: 40,
              resets_at: "2026-11-20T12:00:00Z",
            },
          ],
        },
      ],
    } as unknown as Parameters<typeof buildUsageBlocks>[0];
    const [block] = buildUsageBlocks(usage, [], now);
    expect(block.rows.map((row) => row.expired)).toEqual([true, false]);
  });

  it("shows a dash when no source has data", () => {
    expect(summaryOf([])).toBe("—");
    expect(
      summaryOf(
        [{ ...blocks[0], rows: [{ label: "5h", meter: null, value: null }] }],
        "claude-pro"
      )
    ).toBe("—");
  });
});

describe("two plans with windows (Claude and OpenCode Go)", () => {
  const usage = (resetsAt: string): UsageResponse => ({
    connections: [
      {
        connection: "claude-pro",
        kind: "windows",
        windows: [{ name: "5h", used_percentage: 33, resets_at: resetsAt }],
      },
      {
        connection: "opencode",
        label: "OpenCode",
        kind: "windows",
        windows: [
          { name: "5h", used_percentage: 5, resets_at: resetsAt },
          { name: "week", used_percentage: 40, resets_at: resetsAt },
          { name: "month", used_percentage: 100, resets_at: resetsAt },
        ],
      },
    ],
  });

  it("one block each, with 5h, week and month for OpenCode", () => {
    const blocks = buildUsageBlocks(usage(inMinutes(90)), [CLAUDE], Date.now());
    expect(blocks).toHaveLength(2);
    expect(blocks[1].rows.map((row) => row.label)).toEqual([
      "5h",
      "Week",
      "Month",
    ]);
    expect(summaryOf(blocks, "opencode")).toBe("OpenCode · 5h 5%");
  });

  it("the footer shows a dash for a 5h window whose reset has passed", () => {
    const blocks = buildUsageBlocks(usage(inMinutes(-5)), [CLAUDE], Date.now());
    expect(summaryRow(blocks, "opencode")?.text).toBe("—");
  });
});
