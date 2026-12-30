// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import "@/libs/lang/i18n";
import { afterEach, describe, expect, it, vi } from "vitest";
import ApprovalCard from "./ApprovalCard";
import type { ApprovalCardState } from "@/services/SessionsApprovalsService";

function card(overrides: Partial<ApprovalCardState> = {}): ApprovalCardState {
  return {
    approval_id: "ap-1",
    tool_name: "Bash",
    input: { command: "rm -rf tmp" },
    tool_use_id: "u1",
    created_at: "2026-10-20T10:00:00Z",
    toolCall: null,
    options: [],
    alwaysScope: null,
    view: null,
    decision: null,
    ...overrides,
  };
}

afterEach(() => {
  cleanup();
});

describe("ApprovalCard", () => {
  it("renders the tool, target and command preview", () => {
    render(<ApprovalCard approval={card()} busy={false} onDecide={vi.fn()} />);

    expect(screen.getByText("The agent wants to run")).toBeTruthy();
    // the header names the command and the body shows it as `$ command`
    expect(screen.getAllByText(/rm -rf tmp/)).toHaveLength(2);
  });

  it("sends allow, deny with reason and allow_always", () => {
    const onDecide = vi.fn();
    render(
      <ApprovalCard
        approval={card({
          alwaysScope: { kind: "command", value: "rm -rf tmp" },
        })}
        busy={false}
        onDecide={onDecide}
      />
    );

    fireEvent.click(screen.getByRole("button", { name: /Allow$/ }));
    expect(onDecide).toHaveBeenLastCalledWith("ap-1", "allow");

    fireEvent.click(screen.getByRole("button", { name: /Always allow/ }));
    expect(onDecide).toHaveBeenLastCalledWith("ap-1", "allow_always");

    fireEvent.change(screen.getByLabelText("Reason for denying"), {
      target: { value: "too risky" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Deny/ }));
    expect(onDecide).toHaveBeenLastCalledWith("ap-1", "deny", "too risky");
  });

  it("approves with a and denies with d when the card is focused", () => {
    const onDecide = vi.fn();
    render(<ApprovalCard approval={card()} busy={false} onDecide={onDecide} />);
    const group = screen.getByRole("group", {
      name: /Approval needed for Bash/,
    });

    fireEvent.keyDown(group, { key: "a" });
    expect(onDecide).toHaveBeenLastCalledWith("ap-1", "allow", undefined);

    fireEvent.keyDown(group, { key: "d" });
    expect(onDecide).toHaveBeenLastCalledWith("ap-1", "deny", undefined);
  });

  it("does not react to keys typed in the reason input", () => {
    const onDecide = vi.fn();
    render(<ApprovalCard approval={card()} busy={false} onDecide={onDecide} />);

    fireEvent.keyDown(screen.getByLabelText("Reason for denying"), {
      key: "a",
    });
    expect(onDecide).not.toHaveBeenCalled();
  });

  it("says in the tooltip exactly what always-allow covers", () => {
    render(
      <ApprovalCard
        approval={card({
          options: [
            { optionId: "allow", name: "Yes", kind: "allow_once" },
            {
              optionId: "allow_always",
              name: "Yes, and don't ask again for npm test commands",
              kind: "allow_always",
            },
          ],
          alwaysScope: { kind: "command", value: "git status" },
        })}
        busy={false}
        onDecide={vi.fn()}
      />
    );

    expect(
      screen.getByRole("button", { name: /Always allow/ }).getAttribute("title")
    ).toBe("Always, only for this exact command: git status");
    expect(
      screen.getByRole("button", { name: /Allow$/ }).getAttribute("title")
    ).toBeNull();
  });

  it("offers no always-allow button when the request has no scope", () => {
    render(
      <ApprovalCard
        approval={card({
          options: [
            { optionId: "allow", name: "Approve", kind: "allow_once" },
            { optionId: "deny", name: "Deny", kind: "reject_once" },
          ],
        })}
        busy={false}
        onDecide={vi.fn()}
      />
    );

    expect(screen.getByRole("button", { name: /Allow$/ })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Always allow/ })).toBeNull();
  });

  it("renders two buttons in the fallback when the request has no scope", () => {
    render(<ApprovalCard approval={card()} busy={false} onDecide={vi.fn()} />);

    expect(screen.getByRole("button", { name: /Allow$/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Deny/ })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Always allow/ })).toBeNull();
  });

  it("renders the offered ACP options instead of a fixed pair when they are present", () => {
    const onDecide = vi.fn();
    render(
      <ApprovalCard
        approval={card({
          options: [
            { optionId: "allow", name: "Approve", kind: "allow_once" },
            { optionId: "deny", name: "Deny", kind: "reject_once" },
            {
              optionId: "allow_always",
              name: "Always allow for this session",
              kind: "allow_always",
            },
          ],
        })}
        busy={false}
        onDecide={onDecide}
      />
    );

    expect(screen.getByRole("button", { name: /Allow$/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Deny/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Always allow/ })).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /Always allow/ }));
    expect(onDecide).toHaveBeenLastCalledWith(
      "ap-1",
      "allow_always",
      undefined
    );
  });

  it("collapses to a one-line resolved state", () => {
    render(
      <ApprovalCard
        approval={card({ decision: "allow_always" })}
        busy={false}
        onDecide={vi.fn()}
      />
    );

    expect(screen.getByText("Always allowed")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Allow$/ })).toBeNull();
    expect(screen.queryByLabelText("Reason for denying")).toBeNull();
  });

  it("answers a and d from anywhere on the page when global, but not while typing", () => {
    const onDecide = vi.fn();
    render(
      <>
        <input aria-label="elsewhere" />
        <ApprovalCard
          approval={card()}
          busy={false}
          onDecide={onDecide}
          global
        />
      </>
    );

    fireEvent.keyDown(screen.getByLabelText("elsewhere"), { key: "a" });
    expect(onDecide).not.toHaveBeenCalled();
    fireEvent.keyDown(document.body, { key: "a", ctrlKey: true });
    expect(onDecide).not.toHaveBeenCalled();

    fireEvent.keyDown(document.body, { key: "a" });
    expect(onDecide).toHaveBeenLastCalledWith("ap-1", "allow", undefined);
    fireEvent.keyDown(document.body, { key: "d" });
    expect(onDecide).toHaveBeenLastCalledWith("ap-1", "deny", undefined);
  });

  it("does not listen on the page when not global", () => {
    const onDecide = vi.fn();
    render(<ApprovalCard approval={card()} busy={false} onDecide={onDecide} />);
    fireEvent.keyDown(document.body, { key: "a" });
    expect(onDecide).not.toHaveBeenCalled();
  });

  const diff = {
    type: "diff" as const,
    path: "/work/proj/CLAUDE.md",
    oldText: "a",
    newText: "a\nb",
  };

  it("says who wants what on which file, relative to the project, with the change as a diff", () => {
    render(
      <ApprovalCard
        approval={card({
          tool_name: "Edit",
          input: { file_path: "/work/proj/CLAUDE.md" },
          toolCall: {
            toolCallId: "u1",
            name: "Edit",
            kind: "edit",
            content: [diff],
          },
        })}
        busy={false}
        onDecide={vi.fn()}
        who="Sonnet"
        root="/work/proj"
      />
    );

    expect(screen.getByText("Sonnet wants to edit")).toBeTruthy();
    expect(screen.getByText("CLAUDE.md")).toBeTruthy();
    expect(screen.queryByText("/work/proj/CLAUDE.md")).toBeNull();
  });

  it("says create when the diff starts from nothing", () => {
    render(
      <ApprovalCard
        approval={card({
          tool_name: "Write",
          toolCall: {
            toolCallId: "u1",
            name: "Write",
            kind: "edit",
            content: [{ ...diff, oldText: null }],
          },
        })}
        busy={false}
        onDecide={vi.fn()}
      />
    );

    expect(screen.getByText("The agent wants to create")).toBeTruthy();
  });

  it("words the buttons by option kind, whatever the agent calls them", () => {
    const onDecide = vi.fn();
    render(
      <ApprovalCard
        approval={card({
          options: [
            { optionId: "y", name: "Yes, do it", kind: "allow_once" },
            {
              optionId: "yy",
              name: "Yes, and stop asking",
              kind: "allow_always",
            },
            { optionId: "n", name: "No thanks", kind: "reject_once" },
          ],
        })}
        busy={false}
        onDecide={onDecide}
      />
    );

    expect(screen.getByRole("button", { name: /^Allow$/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Always allow/ })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Deny/ }));
    expect(onDecide).toHaveBeenLastCalledWith("ap-1", "deny", undefined);
    expect(screen.queryByText("Yes, do it")).toBeNull();
  });

  it("words two options of one kind by the card, with the agent's name as detail", () => {
    render(
      <ApprovalCard
        approval={card({
          options: [
            { optionId: "a", name: "Deny", kind: "allow_once" },
            { optionId: "b", name: "Approve", kind: "allow_once" },
          ],
        })}
        busy={false}
        onDecide={vi.fn()}
      />
    );

    expect(screen.getByRole("button", { name: /^Allow Deny$/ })).toBeTruthy();
    expect(
      screen.getByRole("button", { name: /^Allow Approve$/ })
    ).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Deny/ })).toBeNull();
    expect(
      screen.getByText("Deny", { selector: ".perm-option__detail" })
    ).toBeTruthy();
  });

  it("shows the usual four labels for the four option kinds", () => {
    render(
      <ApprovalCard
        approval={card({
          options: [
            { optionId: "a", name: "one", kind: "allow_once" },
            { optionId: "b", name: "two", kind: "allow_always" },
            { optionId: "c", name: "three", kind: "reject_once" },
            { optionId: "d", name: "four", kind: "reject_always" },
          ],
        })}
        busy={false}
        onDecide={vi.fn()}
      />
    );

    expect(screen.getByRole("button", { name: /^Allow$/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /^Always allow$/ })).toBeTruthy();
    expect(screen.getAllByRole("button", { name: /^Deny$/ })).toHaveLength(2);
    expect(document.querySelectorAll(".perm-option__detail")).toHaveLength(0);
  });

  it("shows the whole input as JSON only on demand", () => {
    render(
      <ApprovalCard
        approval={card({
          tool_name: "Bash",
          input: { command: "echo hi", extra: "x" },
          toolCall: {
            toolCallId: "u1",
            name: "Bash",
            kind: "execute",
            rawInput: { command: "echo hi", extra: "x" },
          },
        })}
        busy={false}
        onDecide={vi.fn()}
      />
    );

    expect(screen.queryByText(/"extra": "x"/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Show JSON" }));
    expect(screen.getByText(/"extra": "x"/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Hide JSON" }));
    expect(screen.queryByText(/"extra": "x"/)).toBeNull();
  });

  it("opens the JSON by itself when there is no diff and no command", () => {
    render(
      <ApprovalCard
        approval={card({
          tool_name: "WebFetch",
          input: { url: "https://example.com/a" },
        })}
        busy={false}
        onDecide={vi.fn()}
      />
    );

    expect(screen.getByText(/"url": "https/)).toBeTruthy();
  });

  it("shows a command from the CommandLine field", () => {
    const { container } = render(
      <ApprovalCard
        approval={card({
          tool_name: "run_command",
          input: { CommandLine: "ls -la", WaitMsBeforeAsync: 0 },
          toolCall: {
            toolCallId: "u1",
            name: "run_command",
            kind: "execute",
            rawInput: { CommandLine: "ls -la", WaitMsBeforeAsync: 0 },
          },
        })}
        busy={false}
        onDecide={vi.fn()}
      />
    );

    expect(container.querySelector(".perm-term")?.textContent).toContain(
      "ls -la"
    );
    expect(container.querySelector(".perm-term")?.textContent).not.toBe("$ ");
  });

  it("draws an MCP call by its server and tool, with its arguments open", () => {
    const rawInput = {
      ServerName: "srv",
      ToolName: "tool",
      Arguments: { path: "x" },
    };
    const { container } = render(
      <ApprovalCard
        approval={card({
          tool_name: "call_mcp_tool",
          input: rawInput,
          toolCall: {
            toolCallId: "u1",
            name: "call_mcp_tool",
            kind: "execute",
            rawInput,
          },
          view: {
            type: "other",
            label: "srv · tool",
            summary: "",
            parent_id: null,
          },
        })}
        busy={false}
        onDecide={vi.fn()}
      />
    );

    expect(screen.getByText("The agent wants to use a tool")).toBeTruthy();
    expect(screen.getByText("srv · tool")).toBeTruthy();
    expect(container.querySelector(".perm-term")).toBeNull();
    expect(screen.getByText(/"ServerName": "srv"/)).toBeTruthy();
  });

  it("names a Codex MCP tool to another server readably", () => {
    const rawInput = {
      server: "altro",
      tool: "list_issues",
      arguments: { owner: "acme" },
    };
    const { container } = render(
      <ApprovalCard
        approval={card({
          tool_name: "tool",
          input: rawInput,
          toolCall: {
            toolCallId: "exec-5163",
            title: "mcp.altro.list_issues",
            kind: "execute",
            status: "pending",
            rawInput,
            _meta: { is_mcp_tool_call: true },
          },
          view: {
            type: "other",
            label: "altro · list_issues",
            summary: "",
            parent_id: null,
          },
        })}
        busy={false}
        onDecide={vi.fn()}
      />
    );

    expect(container.querySelector(".tcard__ref")?.textContent).toBe(
      "altro · list issues"
    );
  });

  it("names a Claude MCP tool without its raw name", () => {
    const { container } = render(
      <ApprovalCard
        approval={card({
          tool_name: "mcp__github__create_issue",
          input: {},
          toolCall: {
            toolCallId: "toolu_1",
            name: "mcp__github__create_issue",
            kind: "execute",
            status: "pending",
          },
          view: {
            type: "other",
            label: "mcp__github__create_issue",
            summary: "",
            parent_id: null,
          },
        })}
        busy={false}
        onDecide={vi.fn()}
      />
    );

    expect(container.querySelector(".tcard__ref")?.textContent).toBe(
      "github · create issue"
    );
  });

  it("falls back to the title and opens the JSON when the input has nothing to show", () => {
    const { container } = render(
      <ApprovalCard
        approval={card({
          tool_name: "mystery",
          input: { foo: "bar" },
          toolCall: {
            toolCallId: "u1",
            name: "mystery",
            kind: "execute",
            title: "Run something",
            rawInput: { foo: "bar" },
          },
        })}
        busy={false}
        onDecide={vi.fn()}
      />
    );

    expect(screen.getByText("Run something")).toBeTruthy();
    expect(container.querySelector(".perm-term")).toBeNull();
    expect(screen.getByText(/"foo": "bar"/)).toBeTruthy();
  });

  it("keeps a plain command field as the terminal line", () => {
    const { container } = render(
      <ApprovalCard
        approval={card({
          tool_name: "Bash",
          input: { command: "npm test" },
          toolCall: {
            toolCallId: "u1",
            name: "Bash",
            kind: "execute",
            rawInput: { command: "npm test" },
          },
        })}
        busy={false}
        onDecide={vi.fn()}
      />
    );

    expect(container.querySelector(".perm-term")?.textContent).toContain(
      "npm test"
    );
    expect(screen.queryByText(/"command": "npm test"/)).toBeNull();
  });

  it("shows every command of the request, one terminal line each", () => {
    const { container } = render(
      <ApprovalCard
        approval={card({
          tool_name: "Bash",
          input: { command: "ls -la", CommandLine: "npm test", cmd: "pwd" },
        })}
        busy={false}
        onDecide={vi.fn()}
      />
    );

    const terms = [...container.querySelectorAll(".perm-term")].map(
      (term) => term.textContent
    );
    expect(terms).toHaveLength(3);
    expect(terms[0]).toContain("ls -la");
    expect(terms[1]).toContain("npm test");
    expect(terms[2]).toContain("pwd");
  });

  it("shows the command and the diff together", () => {
    const { container } = render(
      <ApprovalCard
        approval={card({
          tool_name: "Edit",
          input: { command: "apply patch", file_path: "/work/proj/a.py" },
          toolCall: {
            toolCallId: "u1",
            name: "Edit",
            kind: "edit",
            content: [diff],
            rawInput: { command: "apply patch", file_path: "/work/proj/a.py" },
          },
        })}
        busy={false}
        onDecide={vi.fn()}
      />
    );

    expect(container.querySelector(".perm-term")?.textContent).toContain(
      "apply patch"
    );
    expect(container.querySelector(".perm-diff")).not.toBeNull();
  });

  it("shows the command in the header and not the description", () => {
    render(
      <ApprovalCard
        approval={card({
          tool_name: "Bash",
          input: { command: "npm test", description: "runs the tests" },
        })}
        busy={false}
        onDecide={vi.fn()}
      />
    );

    expect(screen.getAllByText(/npm test/).length).toBeGreaterThan(0);
    expect(screen.queryByText(/runs the tests/)).toBeNull();
  });

  it("shows hidden characters in the command and the reference", () => {
    render(
      <ApprovalCard
        approval={card({
          tool_name: "Bash",
          input: { command: "echo \u202e safe", description: "desc" },
          toolCall: {
            toolCallId: "u1",
            name: "Bash",
            kind: "execute",
            rawInput: { command: "echo \u202e safe" },
          },
        })}
        busy={false}
        onDecide={vi.fn()}
      />
    );

    expect(screen.getAllByText(/\\u\{202e\}/).length).toBeGreaterThan(0);
  });

  it("names the command in the header, not the working folder an agent puts in locations", () => {
    const { container } = render(
      <ApprovalCard
        approval={card({
          tool_name: "Bash",
          input: { command: "git status", cwd: "/p" },
          toolCall: {
            toolCallId: "u1",
            name: "Bash",
            kind: "execute",
            rawInput: { command: "git status", cwd: "/p" },
            locations: [{ path: "/p" }],
          },
        })}
        busy={false}
        onDecide={vi.fn()}
        root="/p"
      />
    );

    expect(container.querySelector(".tcard__ref")?.textContent).toBe(
      "git status"
    );
  });

  it("shows the folder a command runs in when it is not the project's own", () => {
    const { container } = render(
      <ApprovalCard
        approval={card({
          tool_name: "Bash",
          input: { command: "npm test", workdir: "/p/sub\u202e" },
          toolCall: {
            toolCallId: "u1",
            name: "Bash",
            kind: "execute",
            rawInput: { command: "npm test", workdir: "/p/sub\u202e" },
          },
        })}
        busy={false}
        onDecide={vi.fn()}
        root="/p"
      />
    );

    expect(container.querySelector(".perm-path code")?.textContent).toBe(
      "sub\\u{202e}"
    );
  });

  it("names the file of every diff and shows its hidden characters", () => {
    const { container } = render(
      <ApprovalCard
        approval={card({
          tool_name: "Edit",
          input: {},
          toolCall: {
            toolCallId: "u1",
            name: "Edit",
            kind: "edit",
            rawInput: {},
            content: [
              { type: "diff", path: "/p/a.py", oldText: "x", newText: "y" },
              {
                type: "diff",
                path: "/p/b.py",
                oldText: "x",
                newText: "ok\u202e",
              },
            ],
          },
        })}
        busy={false}
        onDecide={vi.fn()}
        root="/p"
      />
    );

    const paths = [...container.querySelectorAll(".perm-path code")];
    expect(paths.map((path) => path.textContent)).toEqual(["a.py", "b.py"]);
    expect(screen.getByText("ok\\u{202e}")).toBeTruthy();
  });

  it("keeps the file path in the header when the request has a diff", () => {
    const { container } = render(
      <ApprovalCard
        approval={card({
          tool_name: "Edit",
          input: { command: "git diff", file_path: diff.path },
          toolCall: {
            toolCallId: "u1",
            name: "Edit",
            kind: "edit",
            rawInput: { command: "git diff", file_path: diff.path },
            locations: [{ path: "/p" }],
            content: [diff],
          },
        })}
        busy={false}
        onDecide={vi.fn()}
        root="/work/proj"
      />
    );

    expect(container.querySelector(".tcard__ref")?.textContent).toBe(
      "CLAUDE.md"
    );
  });

  it("shows hidden characters in the always-allow tooltip", () => {
    render(
      <ApprovalCard
        approval={card({
          options: [
            { optionId: "allow", name: "Approve", kind: "allow_once" },
            {
              optionId: "allow_always",
              name: "Always allow for this session",
              kind: "allow_always",
            },
          ],
          alwaysScope: { kind: "command", value: "echo \u202e safe" },
        })}
        busy={false}
        onDecide={vi.fn()}
      />
    );

    expect(
      screen.getByRole("button", { name: /Always allow/ }).getAttribute("title")
    ).toContain("\\u{202e}");
  });
});
