import { execFileSync } from "node:child_process";
import { rmSync } from "node:fs";
import { resolve } from "node:path";
import type { FrameLocator } from "@playwright/test";
import {
  expect,
  frame,
  gitRepo,
  login,
  openHome,
  openRun,
  projectPath,
  replaceLog,
  showSidebar,
  test,
  writeRun,
} from "./fixtures";

/**
 * The session card: the repos and their changes, the subagents of
 * the open session, the quick actions (openers and editors stubbed with page.route) and where
 * the card lives at each width, the side panel included.
 */

const card = (shell: FrameLocator) =>
  shell.getByRole("complementary", { name: "Session details" });

/** A run log in Claude Code's shape: the timestamps drive the subagents' clocks. */
function iso(offsetSeconds: number): string {
  return new Date(Date.now() + offsetSeconds * 1000).toISOString();
}

function task(toolId: string, kind: string, description: string, when: string) {
  return {
    type: "assistant",
    timestamp: when,
    message: {
      role: "assistant",
      content: [
        {
          type: "tool_use",
          id: toolId,
          name: "Task",
          input: { subagent_type: kind, description },
        },
      ],
    },
  };
}

test("the repo section: branch and changes open the diff, and a repo with no commits says so", async ({
  page,
}) => {
  gitRepo("alpha");
  await login(page);
  writeRun("alpha", "CARD-REPO", { status: "done", task: "Diff me" });
  await openRun(page, "alpha", "CARD-REPO");
  const shell = frame(page);

  const section = card(shell);
  await expect(section).toContainText("alpha");
  await expect(section).toContainText("main");
  await expect(section).toContainText("Changes vs main");
  await expect(section).toContainText(/\+\d+ −\d+/);
  await section.getByRole("button", { name: /^Changes vs main/ }).click();
  const diff = shell.getByRole("dialog", { name: "Diff" });
  await expect(diff).toBeVisible();
  await diff.getByRole("button", { name: "Close" }).click();

  // a project that never had a commit: only its git history goes (the memory stays)
  const alpha = projectPath("alpha");
  rmSync(resolve(alpha, ".git"), { recursive: true, force: true });
  execFileSync("git", ["-C", alpha, "init", "-q", "-b", "main"], {
    stdio: "ignore",
  });
  await openRun(page, "alpha", "CARD-REPO");
  await expect(card(shell)).toContainText("main · no commits");
  await expect(
    card(shell).getByRole("button", { name: /Changes vs main/ })
  ).toHaveCount(0);
});

test("the subagents of the open session: one running, one done, and the running time moves", async ({
  page,
}) => {
  await login(page);
  replaceLog("alpha", "CARD-AGENTS", [
    task("toolu-running", "Explore", "Find the files", iso(-70)),
    task("toolu-done", "Plan", "Plan the change", iso(-60)),
    {
      type: "user",
      timestamp: iso(-40),
      message: {
        role: "user",
        content: [
          { type: "tool_result", tool_use_id: "toolu-done", content: "ok" },
        ],
      },
    },
  ]);
  writeRun("alpha", "CARD-AGENTS", { status: "running", task: "Two agents" });
  await openRun(page, "alpha", "CARD-AGENTS");
  const shell = frame(page);

  const section = shell.getByRole("region", { name: "Subagents" });
  await expect(section).toContainText("Subagents · 1 running");
  await expect(section).toContainText("Explore");
  await expect(section).toContainText("Plan");
  await expect(section).toContainText("Find the files");

  // the clock of the running one moves; the finished one keeps the time it took
  const running = section
    .getByRole("listitem")
    .filter({ hasText: "Explore" })
    .locator(".session-card__time");
  const first = await running.innerText();
  await expect
    .poll(() => running.innerText(), { timeout: 10_000 })
    .not.toBe(first);
  await expect(
    section
      .getByRole("listitem")
      .filter({ hasText: "Plan" })
      .locator(".session-card__time")
  ).toHaveText("00:20");
});

test("the quick actions: open the folder and one button per editor row", async ({
  page,
}) => {
  await login(page);
  writeRun("alpha", "CARD-ACTIONS", { status: "done", task: "Actions" });
  // The card is docked from 1300 px of window: this test wants it docked.
  await page.setViewportSize({ width: 1400, height: 900 });
  const editors = [{ command: "true", label: "True editor" }];
  const settings = {
    language: null,
    user_name: "",
    identity: null,
    memory: { remote: "", push: "manual", backup: "", backup_dir: "" },
    editor: { command: "true", resolved: "/usr/bin/true" },
    editors,
    extraction: {
      enabled: false,
      connection: "",
      model: "",
      idle_minutes: 0,
      min_turns: 0,
      stop_min_turns: 0,
    },
    defaults_git: {},
    onboarded: true,
  };
  const rows = [
    { path: ".", editor: "true" },
    { path: "src", editor: "true" },
  ];
  await page.route("**/api/app-settings", (route) =>
    route.fulfill({ json: settings })
  );
  await page.route("**/api/p/*/project-settings", (route) =>
    route.fulfill({
      json: {
        git: {},
        checks: [],
        channels: { loop_limit: 20 },
        editors: rows,
      },
    })
  );
  const opened: Array<{ path: string }> = [];
  const folders: Array<Record<string, unknown>> = [];
  await page.route("**/api/p/*/project/open-editor", async (route) => {
    opened.push(route.request().postDataJSON() as { path: string });
    await route.fulfill({ json: { opened: "editor" } });
  });
  await page.route("**/api/p/*/open", async (route) => {
    folders.push(route.request().postDataJSON() as Record<string, unknown>);
    await route.fulfill({ json: { opened: "stub" } });
  });
  await openRun(page, "alpha", "CARD-ACTIONS");
  const section = card(frame(page));

  // The first row is the project root, written out; each row is a labelled button.
  const root = section.getByRole("button", {
    name: "Open alpha/ in True editor",
  });
  await expect(root).toContainText("Open alpha/ in True editor");
  await expect(
    section.getByRole("button", {
      name: "Open alpha/src/ in True editor",
    })
  ).toBeVisible();
  await expect(section.getByRole("button", { name: /copy/i })).toHaveCount(0);
  const overflow = await section.evaluate(
    (node) => node.scrollWidth - node.clientWidth
  );
  expect(overflow).toBeLessThanOrEqual(0);

  await section.getByRole("button", { name: "Open folder" }).click();
  await expect.poll(() => folders.length).toBe(1);
  expect(folders[0]).toEqual({ target: "folder" });

  await root.click();
  await expect.poll(() => opened.length).toBe(1);
  expect(opened[0]).toEqual({ path: "." });
  await section
    .getByRole("button", { name: "Open alpha/src/ in True editor" })
    .click();
  await expect.poll(() => opened.length).toBe(2);
  expect(opened[1]).toEqual({ path: "src" });

  // An editor this machine does not have: the row shows no button at all.
  await page.unroute("**/api/app-settings");
  await page.route("**/api/app-settings", (route) =>
    route.fulfill({ json: { ...settings, editors: [] } })
  );
  await page.reload();
  await expect(
    card(frame(page)).getByRole("button", { name: /True editor/ })
  ).toHaveCount(0);
  await expect(
    card(frame(page)).getByRole("button", { name: "Open folder" })
  ).toBeVisible();
});

test("the card docks from 1300 px of window, sits behind the header button under it, and gives way to the side panel", async ({
  page,
}) => {
  await login(page);
  writeRun("alpha", "CARD-LAYOUT", { status: "done", task: "Layout" });
  await page.setViewportSize({ width: 1400, height: 900 });
  await openRun(page, "alpha", "CARD-LAYOUT");
  const shell = frame(page);
  const button = shell.getByRole("button", { name: "Session details" });

  // the window is wide: docked beside the chat, no header button
  await expect(card(shell)).toBeVisible();
  await expect(button).toBeHidden();

  // under 1300 px: the header button opens the same card as a popover
  await page.setViewportSize({ width: 1200, height: 800 });
  await expect(card(shell)).toBeHidden();
  await expect(button).toBeVisible();
  await button.click();
  const popover = shell.getByRole("dialog", { name: "Session details" });
  await expect(popover).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(popover).toHaveCount(0);

  // wide again, and a memory file opens the side panel: the card goes, the button comes back
  await page.setViewportSize({ width: 1400, height: 900 });
  await expect(card(shell)).toBeVisible();
  await showSidebar(shell);
  await shell.getByRole("button", { name: /^Memory/ }).click();
  await shell
    .getByRole("dialog", { name: "Memory" })
    .getByRole("button", { name: "project", exact: true })
    .click();
  await expect(card(shell)).toHaveCount(0);
  await expect(button).toBeVisible();
});

test("the new-session page: the card docked from 1300 px, a header bar with the button under it", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  const shell = await openHome(page);
  const button = shell.getByRole("button", { name: "Session details" });

  // the page's own form is there, with the card beside it: the folder action and no session
  await expect(
    shell.getByRole("region", { name: "New session" })
  ).toBeVisible();
  await expect(card(shell)).toBeVisible();
  await expect(
    card(shell).getByRole("button", { name: "Open folder" })
  ).toBeVisible();
  await expect(button).toBeHidden();

  // under 1300 px: the same bar as a session header, with the button and no title
  await page.setViewportSize({ width: 1200, height: 800 });
  await expect(card(shell)).toBeHidden();
  const bar = shell.locator(".center .pane-header--end");
  await expect(bar).toBeVisible();
  await expect(bar.getByRole("heading")).toHaveCount(0);
  await expect(
    bar.getByRole("button", { name: "Session details" })
  ).toBeVisible();
  await expect(button).toBeVisible();
  await button.click();
  await expect(
    shell.getByRole("dialog", { name: "Session details" })
  ).toBeVisible();
});
