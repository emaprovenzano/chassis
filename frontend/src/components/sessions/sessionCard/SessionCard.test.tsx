// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { GitBranch } from "@phosphor-icons/react";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import { useEditors } from "@/hooks/useEditors";
import { useProjectEditors } from "@/hooks/useProjectEditors";
import { copyToClipboard } from "@/services/ExportMarkdownService";
import {
  openProjectEditor,
  openProjectTarget,
} from "@/services/ProjectService";
import { makeRun } from "@/testing/runs";
import { RevealToolProvider } from "@/contexts/RevealToolContext";
import SessionCard from "./SessionCard";

vi.mock("@/hooks/useEditors", () => ({ useEditors: vi.fn() }));
vi.mock("@/hooks/useProjectEditors", () => ({
  useProjectEditors: vi.fn(),
}));
vi.mock("@/services/ExportMarkdownService", async (importOriginal) => ({
  ...(await importOriginal<
    typeof import("@/services/ExportMarkdownService")
  >()),
  copyToClipboard: vi.fn(),
}));
vi.mock("@/services/ProjectService", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/services/ProjectService")>()),
  openProjectTarget: vi.fn().mockResolvedValue("SUCCESS"),
  openProjectEditor: vi.fn().mockResolvedValue("SUCCESS"),
}));

const REPOS = [
  { path: ".", branch: "main", default_branch: "main", dirty: true },
];

function summary(overrides: Partial<RunSummary> = {}): RunSummary {
  return makeRun({
    run_id: "S-1",
    task: "task",
    kind: "session",
    connection: "claude-pro",
    model: "opus",
    cwd: "/workspace",
    status: "running",
    started_at: "2026-10-20T10:00:00Z",
    repo: null,
    branch: null,
    pid: null,
    ended_at: null,
    parent: null,
    effective_status: "running",
    elapsed_s: 60,
    now: null,
    subagents: null,
    ...overrides,
  });
}

function renderCard(run: RunSummary, variant: "docked" | "button" = "docked") {
  return render(
    <SessionCard
      run={run}
      variant={variant}
      projectRoot="/w/space"
      repos={REPOS}
      changes={{ ".": { added: 0, deleted: 0 } }}
      rootName="demo"
      onOpenDiff={vi.fn()}
    />
  );
}

beforeEach(() => {
  vi.mocked(useEditors).mockReturnValue({
    command: "",
    resolved: null,
    editors: [],
  });
  vi.mocked(useProjectEditors).mockReturnValue([]);
});

afterEach(cleanup);

describe("SessionCard subagents", () => {
  it("lists them with their name, one-line description and time, and counts the running ones", () => {
    renderCard(
      summary({
        subagents: [
          {
            tool_use_id: "t1",
            name: "Explore",
            description: "Look at the parser and say what it does",
            status: "done",
            started_seq: 1,
            started_at: "2026-10-20T10:00:00Z",
            ended_at: "2026-10-20T10:01:30Z",
          },
          {
            tool_use_id: "t2",
            name: "Plan",
            description: "Plan the change",
            status: "running",
            started_seq: 5,
            started_at: new Date(Date.now() - 65_000).toISOString(),
            ended_at: null,
          },
        ],
      })
    );

    expect(screen.getByText("Subagents · 1 running")).toBeTruthy();
    expect(screen.getByText("Explore")).toBeTruthy();
    expect(
      screen
        .getByRole("button", {
          name: /Explore.*Look at the parser and say what it does/,
        })
        .getAttribute("title")
    ).toBe("Look at the parser and say what it does");
    expect(screen.getByText("01:30")).toBeTruthy(); // how long the done one took
    expect(screen.getByText("Plan")).toBeTruthy();
    expect(screen.getByText(/^0?1:0\d$/)).toBeTruthy(); // the running one, since it started
  });

  it("opens the call in the chat when a row is clicked, and shows a stopped one", () => {
    const openSubagent = vi.fn();
    render(
      <RevealToolProvider actions={{ openSubagent, canOpenSubagent: true }}>
        <SessionCard
          run={summary({
            subagents: [
              {
                tool_use_id: "t1",
                name: "explore",
                description: "Elenca file",
                status: "stopped",
                started_seq: 1,
                started_at: "2026-10-20T10:00:00Z",
                ended_at: "2026-10-20T10:00:05Z",
              },
            ],
          })}
          variant="docked"
          projectRoot="/w/space"
          repos={REPOS}
          changes={{ ".": { added: 0, deleted: 0 } }}
          rootName="demo"
          onOpenDiff={vi.fn()}
        />
      </RevealToolProvider>
    );

    expect(screen.getByText("Subagents · 0 running")).toBeTruthy();
    expect(document.querySelector(".is-stopped")).not.toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /explore/ }));
    expect(openSubagent).toHaveBeenCalledWith("t1");
  });

  it("marks a failed one and hides the section when the session has none", () => {
    const { container, rerender } = renderCard(
      summary({
        subagents: [
          {
            tool_use_id: "t1",
            name: "Explore",
            description: "Look",
            status: "error",
            started_seq: 1,
            started_at: "2026-10-20T10:00:00Z",
            ended_at: "2026-10-20T10:00:05Z",
          },
        ],
      })
    );
    expect(screen.getByText("Subagents · 0 running")).toBeTruthy();
    expect(
      container.querySelector(".session-card__status.is-error")
    ).not.toBeNull();

    rerender(
      <SessionCard
        run={summary({ subagents: null })}
        variant="docked"
        projectRoot="/w/space"
        repos={REPOS}
        changes={{ ".": { added: 0, deleted: 0 } }}
        rootName="demo"
        onOpenDiff={vi.fn()}
      />
    );
    expect(screen.queryByText(/Subagents/)).toBeNull();
  });
});

describe("SessionCard sections", () => {
  it("shows no session numbers any more: the chat readout has them", () => {
    renderCard(
      summary({
        context_tokens: 48_000,
        context_window: 200_000,
        num_turns: 12,
        cost_usd: 0.42,
      })
    );
    expect(screen.queryByText("Session")).toBeNull();
    expect(screen.queryByText("48k / 200k")).toBeNull();
    expect(screen.queryByText("Turns")).toBeNull();
    expect(screen.queryByText("~$0.42")).toBeNull();
  });

  it("shows only the two quick actions when the session has nothing else", () => {
    const { container } = render(
      <SessionCard
        run={summary()}
        variant="docked"
        projectRoot="/w/space"
        repos={[]}
        changes={{}}
        rootName=""
        onOpenDiff={vi.fn()}
      />
    );
    expect(container.querySelector(".repo-card__repos")).toBeNull();
    expect(screen.queryByText(/Subagents/)).toBeNull();
    expect(screen.getByRole("button", { name: "Open folder" })).toBeTruthy();
    // No saved editor row: the folder action is the only quick action.
    expect(
      screen.queryByRole("button", { name: /^Open (?!folder)/ })
    ).toBeNull();
    expect(screen.queryByRole("button", { name: /copy/i })).toBeNull();
  });
});

describe("SessionCard actions", () => {
  it("opens the folder in words and an icon, as a quiet row", () => {
    renderCard(summary());
    const row = screen.getByRole("button", { name: "Open folder" });
    expect(row.className).toContain("button--ghost");
    expect(row.className).toContain("session-card__action");
    expect(row.querySelector(".session-card__action-label")?.textContent).toBe(
      "Open folder"
    );
    expect(row.getAttribute("title")).toBe("Open folder");
    fireEvent.click(row);
    expect(openProjectTarget).toHaveBeenCalledWith("folder");
    expect(copyToClipboard).not.toHaveBeenCalled();
  });

  it("shows each editor row as a row too, with its label truncating in the card", () => {
    vi.mocked(useEditors).mockReturnValue({
      command: "code",
      resolved: "/usr/bin/code",
      editors: [{ command: "code", label: "VS Code", icon: "" }],
    });
    vi.mocked(useProjectEditors).mockReturnValue([
      { path: "backend", editor: "code" },
    ]);
    renderCard(summary());

    const text = "Open demo/backend/ in VS Code";
    const row = screen.getByRole("button", { name: text });
    expect(row.className).toContain("button--ghost");
    expect(row.className).toContain("session-card__action");
    expect(row.className).not.toContain("button--sm");
    expect(row.className).not.toContain("button--grow");
    expect(row.getAttribute("title")).toBe(text);
    expect(row.querySelector(".session-card__action-label")?.textContent).toBe(
      text
    );
  });

  it("shows one button per row, only for an editor found on this machine", () => {
    const { rerender } = renderCard(summary());
    expect(
      screen.queryByRole("button", { name: /^Open (?!folder)/ })
    ).toBeNull();

    vi.mocked(useEditors).mockReturnValue({
      command: "code",
      resolved: "/usr/bin/code",
      editors: [
        { command: "code", label: "VS Code", icon: "" },
        { command: "zed", label: "Zed", icon: "" },
      ],
    });
    vi.mocked(useProjectEditors).mockReturnValue([
      { path: ".", editor: "code" },
      { path: "backend", editor: "zed" },
      { path: "gone", editor: "no-such-editor" },
    ]);
    rerender(
      <SessionCard
        run={summary()}
        variant="docked"
        projectRoot="/w/space"
        repos={REPOS}
        changes={{ ".": { added: 0, deleted: 0 } }}
        rootName="demo"
        onOpenDiff={vi.fn()}
      />
    );

    // The row whose editor is not found has no button.
    expect(
      screen.queryByRole("button", { name: /no-such-editor|gone/ })
    ).toBeNull();
    fireEvent.click(
      screen.getByRole("button", { name: "Open demo/backend/ in Zed" })
    );
    expect(openProjectEditor).toHaveBeenCalledWith("backend");
    expect(
      screen.getByRole("button", { name: "Open demo/ in VS Code" })
    ).toBeTruthy();
  });
});

describe("SessionCard layout", () => {
  it("is a column beside the chat when docked", () => {
    const { container } = renderCard(summary());
    expect(container.querySelector(".session-card--docked")).not.toBeNull();
  });

  it("opens the same card from a header button", () => {
    renderCard(summary(), "button");
    expect(screen.queryByText("demo")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Session details" }));
    expect(
      screen.getByRole("dialog", { name: "Session details" })
    ).toBeTruthy();
    expect(screen.getByText("demo")).toBeTruthy();
  });

  it("draws the header button with the GitBranch glyph", () => {
    renderCard(summary(), "button");
    const button = screen.getByRole("button", { name: "Session details" });
    const shown = button.querySelector("svg path")?.getAttribute("d");
    const reference = render(<GitBranch aria-hidden="true" />);
    expect(shown).toBe(
      reference.container.querySelector("path")?.getAttribute("d")
    );
  });
});
