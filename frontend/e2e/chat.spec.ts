import {
  appendLog,
  expect,
  expectNoOverflow,
  frame,
  login,
  openRun,
  replaceLog,
  test,
  writeRun,
} from "./fixtures";

/**
 * The thread of a session, rendered from the log on disk: a finished turn folded behind one row,
 * tool rows and the plan, the guard notice, approval cards, the channel draft, and a toast.
 */

const at = (second: number) => `2026-10-26T10:00:${String(second).padStart(2, "0")}Z`;
const acp = (type: string, body: Record<string, unknown>) => ({
  source: "acp",
  ts: new Date().toISOString(),
  type,
  ...body,
});

/** A Claude-format transcript: one turn with an edit, a shell command and a plan. */
function claudeTurn(): Array<Record<string, unknown>> {
  const assistant = (content: unknown[], second: number) => ({
    type: "assistant",
    message: { role: "assistant", content },
    timestamp: at(second),
  });
  return [
    { type: "system", subtype: "init", model: "claude-sonnet-5-5", timestamp: at(0) },
    {
      type: "user",
      message: { role: "user", content: [{ type: "text", text: "Please edit the file." }] },
      timestamp: at(1),
    },
    assistant(
      [
        { type: "text", text: "Editing the file now." },
        {
          type: "tool_use",
          id: "toolu_edit",
          name: "Edit",
          input: { file_path: "/w/proj/src/x.py", old_string: "old line", new_string: "new line" },
        },
      ],
      2
    ),
    {
      type: "user",
      message: {
        role: "user",
        content: [
          {
            type: "tool_result",
            tool_use_id: "toolu_edit",
            content: [{ type: "text", text: "The file has been updated." }],
            is_error: false,
          },
        ],
      },
      timestamp: at(3),
    },
    assistant([{ type: "tool_use", id: "toolu_bash", name: "Bash", input: { command: "ls -la" } }], 4),
    assistant(
      [
        {
          type: "tool_use",
          id: "toolu_todo",
          name: "TodoWrite",
          input: {
            todos: [
              { content: "Read the spec", status: "completed" },
              { content: "Edit the file", status: "in_progress" },
            ],
          },
        },
      ],
      5
    ),
    assistant([{ type: "text", text: "All finished, here is the answer." }], 20),
    { type: "result", subtype: "success", result: "Done.", total_cost_usd: 0.01, num_turns: 1 },
  ];
}

test("a finished turn is folded behind one row; the tool rows and the plan open on request", async ({ page }) => {
  await login(page);
  replaceLog("alpha", "R-1", claudeTurn());
  writeRun("alpha", "R-1", { status: "done", task: "Fold the turn", seq: 3 });
  await openRun(page, "alpha", "R-1");
  const shell = frame(page);
  await expectNoOverflow(shell);

  // the question and the answer are in the open, the work is one row
  await expect(shell.getByText("Please edit the file.")).toBeVisible();
  await expect(shell.getByText("All finished, here is the answer.")).toBeVisible();
  const folded = shell.getByRole("button", { name: /^Worked for .* · 2 tools$/ });
  await expect(folded).toHaveAttribute("aria-expanded", "false");
  await expect(shell.getByText("Editing the file now.")).toHaveCount(0);

  await folded.click();
  await expect(folded).toHaveAttribute("aria-expanded", "true");
  await expect(shell.getByText("Editing the file now.")).toBeVisible();
  // a tool row names the tool, the file and what changed; the command appears once
  const edit = shell.getByRole("button", { name: /^Edit \/w\/proj\/src\/x\.py \+1 −1/ });
  await expect(edit).toBeVisible();
  await expect(shell.getByText("ls -la")).toHaveCount(1);
  const plan = shell.getByRole("button", { name: "Plan 1 / 2" });
  await expect(plan).toBeVisible();
  await expect(shell.getByRole("listitem").filter({ hasText: "Read the spec" })).toBeVisible();
  await expect(shell.getByRole("listitem").filter({ hasText: "Edit the file" })).toBeVisible();

  await edit.click();
  await expect(shell.getByText("old line")).toBeVisible();
  await expect(shell.getByText("new line")).toBeVisible();
  await expectNoOverflow(shell);
});

test("the guard notice and the approval cards of a replayed log", async ({ page }) => {
  await login(page);
  writeRun("alpha", "R-2", { status: "idle", live: true, task: "Guarded" });
  appendLog(
    "alpha",
    "R-2",
    acp("update", {
      update: {
        sessionUpdate: "notice",
        severity: "warning",
        code: "outside_roots",
        title: "write denied",
        path: "/w/a.py",
        roots: ["/w/proj"],
        description: "raw reason",
      },
    }),
    // asked and never answered: a replay cannot show it as pending
    acp("permission_request", {
      permission: {
        approval_id: "ap-1",
        toolCall: { toolCallId: "tc1", title: "Bash", kind: "execute", rawInput: { command: "rm -rf build" }, status: "pending" },
        options: [
          { optionId: "allow", name: "Allow", kind: "allow_once" },
          { optionId: "deny", name: "Deny", kind: "reject_once" },
        ],
      },
    }),
    acp("permission_request", {
      permission: {
        approval_id: "ap-2",
        toolCall: { toolCallId: "tc2", title: "Edit", kind: "edit", rawInput: { file_path: "/w/b.py" }, status: "pending" },
        options: [{ optionId: "allow", name: "Allow", kind: "allow_once" }],
      },
    }),
    acp("permission_resolved", {
      permission: { approval_id: "ap-2", outcome: { outcome: "selected", optionId: "allow" } },
    })
  );
  await openRun(page, "alpha", "R-2");
  const shell = frame(page);

  const notice = shell.getByRole("status").filter({ hasText: "Chassis blocked the edit of /w/a.py" });
  await expect(notice).toBeVisible();
  await expect(notice).toContainText("The orchestrator writes only in /w/proj");
  await notice.getByText("Details").click();
  await expect(notice.getByText("raw reason")).toBeVisible();

  await expect(shell.getByRole("button", { name: /^Edit \/w\/b\.py approved/ })).toBeVisible();
  await expect(shell.getByRole("button", { name: /^Bash rm -rf build resolved/ })).toBeVisible();
  // nobody can answer a card from a replay: no Allow, no Deny
  await expect(shell.getByRole("button", { name: "Allow" })).toHaveCount(0);
  await expect(shell.getByRole("button", { name: "Deny" })).toHaveCount(0);
});

test("a channel draft, a pending message and a skipped gate render in the thread", async ({ page }) => {
  await login(page);
  writeRun("alpha", "S-1", { status: "idle", live: true, task: "Channel test" });
  appendLog(
    "alpha",
    "S-1",
    acp("channel", {
      channel: {
        kind: "draft",
        draft_id: "cd-e2e",
        message_id: 1,
        from: "S-1",
        from_title: "Orchestrator",
        target: { session: "S-2" },
        text: "please review the diff",
        status: "draft",
      },
    }),
    acp("channel", {
      channel: {
        kind: "message",
        message_id: 2,
        channel_id: "ch-e2e",
        from: "S-1",
        from_title: "Orchestrator",
        to: "S-2",
        to_title: "Builder",
        text: "a message still waiting",
        status: "pending",
      },
    }),
    acp("channel", {
      channel: {
        kind: "gate",
        message_id: null,
        gate: {
          ok: true,
          number: 1,
          summary: "nothing to run",
          commands: [],
          duration_ms: 0,
          skipped: "no checks configured for these repos",
        },
      },
    })
  );
  await openRun(page, "alpha", "S-1");
  const shell = frame(page);
  await expectNoOverflow(shell);

  await expect(shell.getByRole("button", { name: /^Channel draft/ })).toBeVisible();
  await expect(shell.getByRole("button", { name: "Invia" })).toBeVisible();
  await expect(shell.getByRole("button", { name: "Annulla" })).toBeVisible();
  await expect(shell.getByRole("button", { name: "Send now" })).toBeVisible();
  await expect(shell.getByText("a message still waiting")).toBeVisible();
  await expect(shell.getByText("skipped — no checks configured")).toBeVisible();
});

test("a failed action shows one toast at the bottom right", async ({ page }) => {
  await login(page);
  // a run the server does not know (written after it started) cannot be renamed: the action fails
  const shell = frame(page);
  writeRun("alpha", "R-3", { status: "idle", live: true, task: "Rename me" });
  await openRun(page, "alpha", "R-3");
  await shell.getByRole("option", { name: /Rename me/ }).click({ button: "right" });
  await shell.getByRole("menuitem", { name: "Rename" }).click();
  const input = shell.getByRole("textbox", { name: "Rename Rename me" });
  await input.fill("Renamed");
  await input.press("Enter");

  const toast = shell.getByRole("alert").filter({ hasText: "Could not rename the run" });
  await expect(toast).toHaveCount(1);
  await expect(toast).toBeVisible();
  const view = page.viewportSize()!;
  // the toast slides in: wait until it has settled inside the window
  await expect
    .poll(async () => {
      const at = (await toast.boundingBox())!;
      return at.x + at.width;
    })
    .toBeLessThanOrEqual(view.width);
  const box = (await toast.boundingBox())!;
  expect(box.x + box.width, "the toast ends inside the window").toBeLessThanOrEqual(view.width);
  expect(box.x, "the toast is in the right half").toBeGreaterThan(view.width / 2);
  expect(box.y + box.height, "the toast is in the lower half").toBeGreaterThan(view.height / 2);
  expect(box.y + box.height, "the toast ends inside the window").toBeLessThanOrEqual(view.height);
});
