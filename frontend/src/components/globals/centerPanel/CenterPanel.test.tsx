// @vitest-environment jsdom
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ReactNode } from "react";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import { fetchDiff } from "@/api/FilesApi";
import { ReposProvider } from "@/contexts/ReposContext";
import { useMediaQuery } from "@/hooks/useMediaQuery";
import CenterPanel from "./CenterPanel";
import { makeRun } from "@/testing/runs";
import centerCss from "./CenterPanel.scss?inline";
import localOnlyCss from "@/components/memory/localOnlyLine/LocalOnlyLine.scss?inline";

vi.mock("@/api/FilesApi", () => ({ fetchDiff: vi.fn() }));
vi.mock("@/hooks/useMediaQuery", () => ({ useMediaQuery: vi.fn() }));
vi.mock("@/components/chat/chatView/ChatView", () => ({
  default: ({
    headerExtra,
    aside,
  }: {
    headerExtra?: ReactNode;
    aside?: ReactNode;
  }) => (
    <div>
      chat view
      {headerExtra}
      {aside}
    </div>
  ),
}));
vi.mock("@/components/runs/runView/RunView", () => ({
  default: () => <div>run view</div>,
}));
vi.mock("@/components/sessions/recapView/RecapView", () => ({
  default: () => <div>recap view</div>,
}));

function summary(overrides: Partial<RunSummary> = {}): RunSummary {
  return makeRun({
    run_id: "S-1",
    task: "task",
    kind: "command",
    connection: "deepseek",
    model: "deepseek-v4-flash",
    cwd: "/workspace",
    status: "done",
    started_at: "2026-10-20T10:00:00Z",
    repo: null,
    branch: null,
    pid: null,
    ended_at: "2026-10-20T10:01:00Z",
    parent: null,
    effective_status: "done",
    elapsed_s: 60,
    now: null,
    cost_usd: 0.01,
    num_turns: 1,
    ...overrides,
  });
}

function renderPanel(run: RunSummary | null) {
  return render(
    <CenterPanel
      run={run}
      runs={[]}
      onOpenRun={vi.fn()}
      onSessionClosed={vi.fn()}
    />
  );
}

beforeEach(() => {
  // A wide window by default; the tests below make it narrow.
  vi.mocked(useMediaQuery).mockReturnValue(true);
});

afterEach(() => {
  cleanup();
});

describe("CenterPanel", () => {
  it("opens session runs in ChatView", () => {
    renderPanel(summary({ kind: "session" }));

    expect(screen.getByText("chat view")).toBeTruthy();
    expect(screen.queryByText("run view")).toBeNull();
  });

  it("keeps other runs in RunView", () => {
    renderPanel(summary({ kind: "command" }));

    expect(screen.getByText("run view")).toBeTruthy();
    expect(screen.queryByText("chat view")).toBeNull();
  });
});

describe("repo card", () => {
  const REPOS = [
    {
      path: "chassis",
      branch: "feature/x",
      default_branch: "master",
      dirty: true,
    },
  ];

  function renderWithRepos(sidePanelOpen: boolean) {
    vi.mocked(fetchDiff).mockResolvedValue({
      repo: "chassis",
      base: "master",
      head: "feature/x",
      diff: "",
      truncated: false,
      files: [{ path: "a.ts", added: 5, deleted: 1 }],
    });
    return render(
      <ReposProvider value={REPOS}>
        <CenterPanel
          run={summary({ kind: "session" })}
          runs={[]}
          sidePanelOpen={sidePanelOpen}
          onOpenRun={vi.fn()}
          onSessionClosed={vi.fn()}
        />
      </ReposProvider>
    );
  }

  it("is docked beside the chat, with the real counts, while the side panel is closed", async () => {
    const { container } = renderWithRepos(false);

    expect(await screen.findByText("+5")).toBeTruthy();
    expect(fetchDiff).toHaveBeenCalledWith("chassis", "master", "feature/x");
    expect(container.querySelector(".session-card--docked")).not.toBeNull();
  });

  it("collapses into the header button while the side panel is open", async () => {
    const { container } = renderWithRepos(true);

    await waitFor(() => expect(fetchDiff).toHaveBeenCalled());
    expect(container.querySelector(".session-card--docked")).toBeNull();
    expect(
      screen.getByRole("button", { name: "Session details" })
    ).toBeTruthy();
  });
});

describe("the card by the window's width", () => {
  it("docks the card from 1300 px of window, with no header button", () => {
    const { container } = renderPanel(summary({ kind: "session" }));

    expect(vi.mocked(useMediaQuery)).toHaveBeenCalledWith(
      "(min-width: 1300px)"
    );
    expect(container.querySelector(".session-card--docked")).not.toBeNull();
    expect(
      screen.queryByRole("button", { name: "Session details" })
    ).toBeNull();
  });

  it("leaves only the header button under 1300 px, in a session", () => {
    vi.mocked(useMediaQuery).mockReturnValue(false);
    const { container } = renderPanel(summary({ kind: "session" }));

    expect(container.querySelector(".session-card--docked")).toBeNull();
    expect(
      screen.getByRole("button", { name: "Session details" })
    ).toBeTruthy();
  });

  it("stands on the new-session page too, with no subagents section", () => {
    const { container } = render(
      <ReposProvider
        value={[
          { path: ".", branch: "main", default_branch: "main", dirty: false },
        ]}
      >
        <CenterPanel
          run={null}
          runs={[]}
          home={<div>new session form</div>}
          projectRoot="/w/alpha"
          rootName="alpha"
          onOpenRun={vi.fn()}
          onSessionClosed={vi.fn()}
        />
      </ReposProvider>
    );

    expect(screen.getByText("new session form")).toBeTruthy();
    expect(
      container.querySelector(".center__home .session-card--docked")
    ).not.toBeNull();
    expect(container.querySelector(".pane-header--end")).toBeNull();
    expect(screen.queryByText(/Subagents/)).toBeNull();
    expect(screen.getByRole("button", { name: "Open folder" })).toBeTruthy();
  });

  it("gives the new-session page a header bar with the button under 1300 px", () => {
    vi.mocked(useMediaQuery).mockReturnValue(false);
    const { container } = render(
      <CenterPanel
        run={null}
        runs={[]}
        home={<div>new session form</div>}
        onOpenRun={vi.fn()}
        onSessionClosed={vi.fn()}
      />
    );

    const bar = container.querySelector(".pane-header--end");
    expect(bar).not.toBeNull();
    expect(bar?.querySelector("h1")).toBeNull();
    expect(
      bar?.querySelector("button[aria-label='Session details']")
    ).not.toBeNull();
    expect(container.querySelector(".session-card--docked")).toBeNull();
    expect(screen.getByText("new session form")).toBeTruthy();
  });
});

describe("the starting page's header", () => {
  it("has the session's header with the first message as its title, and the chat's skeleton", () => {
    const { container } = render(
      <CenterPanel
        run={null}
        runs={[]}
        home={<div>starting body</div>}
        homeTitle="count the files"
        onOpenRun={vi.fn()}
        onSessionClosed={vi.fn()}
      />
    );

    const bar = container.querySelector(".pane-header");
    expect(bar?.querySelector("h1")?.textContent).toBe("count the files");
    expect(bar?.className).not.toContain("pane-header--end");
    expect(
      bar?.querySelector("button[aria-label='Session details']")
    ).toBeNull();
    // The same skeleton as the chat, with the card as the last child of the split.
    expect(
      container.querySelector(
        ".chat-split .chat-main .chat-body .scroll .thread.chat-thread"
      )?.textContent
    ).toContain("starting body");
    const split = container.querySelector(".chat-split");
    expect(
      split?.lastElementChild?.classList.contains("session-card--docked")
    ).toBe(true);
    expect(container.querySelector(".center__home")).toBeNull();
  });

  it("keeps that title and puts the card button in it when the window is narrow", () => {
    vi.mocked(useMediaQuery).mockReturnValue(false);
    const { container } = render(
      <CenterPanel
        run={null}
        runs={[]}
        home={<div>starting body</div>}
        homeTitle="count the files"
        onOpenRun={vi.fn()}
        onSessionClosed={vi.fn()}
      />
    );

    const bar = container.querySelector(".pane-header");
    expect(bar?.querySelector("h1")?.textContent).toBe("count the files");
    expect(bar?.className).not.toContain("pane-header--end");
    expect(
      bar?.querySelector("button[aria-label='Session details']")
    ).not.toBeNull();
    expect(container.querySelector(".session-card--docked")).toBeNull();
  });
});

describe("the home layout with the local-only row", () => {
  it("stacks the row above the form and keeps its link and close beside the text", () => {
    const body =
      centerCss.match(/\.center__home-body\s*\{([^}]*)\}/)?.[1] ?? "";
    expect(body).toMatch(/flex-direction\s*:\s*column/);

    const row = localOnlyCss.match(/\.no-remote-home\s*\{([^}]*)\}/)?.[1] ?? "";
    expect(row).toMatch(/flex\s*:\s*none/);

    const text =
      localOnlyCss.match(
        /\.no-remote-home\s+\.local-only__text\s*\{([^}]*)\}/
      )?.[1] ?? "";
    expect(text).toMatch(/flex\s*:\s*0\s+1\s+auto/);
  });
});
