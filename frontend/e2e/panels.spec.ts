import {
  expect,
  expectModalNoOverflow,
  expectNoOverflow,
  frame,
  gitRepo,
  openDiff,
  login,
  openHome,
  openRun,
  queueNote,
  test,
  writeRun,
  writeTodo,
} from "./fixtures";

/** The two modals opened from a session and from the sidebar: the diff of the repos, and Memory. */

test("the repo card opens the diff modal: file list, new files and the diff of each", async ({ page }) => {
  gitRepo("alpha"); // tracked.txt changed, brand-new.txt untracked
  await login(page);
  writeRun("alpha", "R-1", { status: "done", task: "Diff me" });
  await openRun(page, "alpha", "R-1");
  const shell = frame(page);

  const card = shell.getByRole("complementary", { name: "Session details" });
  await expect(card).toContainText("alpha");
  await expect(card).toContainText("main");
  const diff = await openDiff(shell);
  await expectModalNoOverflow(diff);
  await expect(diff.getByRole("button", { name: "Repository" })).toContainText("alpha");
  await expect(diff.getByRole("button", { name: "Compare" })).toContainText("Working tree");
  const files = diff.getByRole("list", { name: "Changed files" });
  await expect(files.getByRole("button", { name: /^tracked\.txt \+1 −1/ })).toBeVisible();
  // a file that git does not know yet is in the list too
  await expect(files.getByRole("button", { name: /^brand-new\.txt \+1 −0/ })).toBeVisible();

  await expect(diff.getByRole("region", { name: "Diff of tracked.txt" })).toContainText("two changed");
  await files.getByRole("button", { name: /^brand-new\.txt/ }).click();
  await expect(diff.getByRole("region", { name: "Diff of brand-new.txt" })).toContainText("a new file");

  await diff.getByRole("button", { name: "Close" }).click();
  await expect(diff).toHaveCount(0);
});

test("Memory opens as a modal: files, todo, specs, history and the queue", async ({ page }) => {
  const shell = await openHome(page, "alpha", () => writeTodo("alpha", "m1", "Check the memory modal"));
  await shell.getByRole("button", { name: "Memory" }).click();
  const memory = shell.getByRole("dialog", { name: "Memory" });
  await expect(memory).toBeVisible();
  await expectNoOverflow(shell);
  await expectModalNoOverflow(memory);

  const sections = memory.getByRole("navigation", { name: "Memory sections" });
  for (const name of ["Files", "Todo", "Spec", "History", "Queue"]) {
    await expect(sections.getByRole("button", { name })).toBeVisible();
  }

  // Files: the project's own memory, opened as facts
  await expect(memory.getByRole("banner").getByRole("heading", { name: "Files" })).toBeVisible();

  await sections.getByRole("button", { name: "Todo" }).click();
  await expect(memory.getByText("Check the memory modal")).toBeVisible();

  await sections.getByRole("button", { name: "Spec" }).click();
  await expect(memory.getByText("This project has no specs/INDEX.md yet, or it lists no spec.")).toBeVisible();

  await sections.getByRole("button", { name: "History" }).click();
  await expect(memory.getByRole("list", { name: "Memory commits" }).getByRole("listitem").first()).toBeVisible();

  await sections.getByRole("button", { name: "Queue" }).click();
  await expect(memory.getByText(/No notes waiting/)).toBeVisible();

  await memory.getByRole("button", { name: "Close" }).click();
  await expect(memory).toHaveCount(0);
});

test("a memory file opens in the side panel, as facts or as the file text", async ({ page }) => {
  const shell = await openHome(page);
  await shell.getByRole("button", { name: "Memory" }).click();
  const memory = shell.getByRole("dialog", { name: "Memory" });
  await memory.getByRole("button", { name: "project", exact: true }).click();

  // the modal gets out of the way; the file is in the panel beside the page
  await expect(memory).toHaveCount(0);
  await expect(shell.getByText("project.md").first()).toBeVisible();
  await expect(shell.getByText("stated")).toBeVisible();
  await shell.getByRole("tab", { name: "File text" }).click();
  await expect(shell.getByText("- project.md [stated]")).toBeVisible();
  await expectNoOverflow(shell);

  await shell.getByRole("button", { name: "Close panel" }).click();
  await expect(shell.getByText("stated")).toHaveCount(0);
});

test("a note waiting in the queue shows on the Memory button and can be rejected there", async ({ page }) => {
  const shell = await openHome(page, "alpha", () => queueNote("alpha", "Remember the e2e queue"));
  const button = shell.getByRole("button", { name: /^Memory/ });
  await expect(button.getByLabel("1 proposals for your memory")).toBeVisible();

  await button.click();
  const memory = shell.getByRole("dialog", { name: "Memory" });
  await memory.getByRole("navigation", { name: "Memory sections" }).getByRole("button", { name: "Queue" }).click();
  await expect(memory.getByText("Remember the e2e queue")).toBeVisible();
  // rejecting asks for an optional reason first
  await memory.getByRole("button", { name: "Reject", exact: true }).first().click();
  await memory.getByRole("textbox", { name: "Reason" }).fill("not needed");
  await memory.getByRole("button", { name: "Reject", exact: true }).last().click();
  await expect(memory.getByText("Remember the e2e queue")).toHaveCount(0);
  await expect(memory.getByText(/No notes waiting/)).toBeVisible();
  await memory.getByRole("button", { name: "Close" }).click();
  await expect(button.getByLabel(/proposals for your memory/)).toHaveCount(0);
});
