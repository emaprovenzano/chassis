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
  showSidebar,
  test,
  writeRun,
} from "./fixtures";

/** A phone (390 px): the drawer, the panes, the sheets, and nothing that scrolls sideways. */

test.use({ viewport: { width: 390, height: 844 } });

test("the home opens on the form; Browse opens the drawer, a session opens the chat, Main goes back", async ({ page }) => {
  const shell = await openHome(page, "alpha", () =>
    writeRun("alpha", "S-1", { task: "Phone session", status: "idle", live: true })
  );
  const app = shell.locator(".app-shell");
  const nav = shell.getByRole("navigation", { name: "Panes" });
  const sidebar = shell.getByRole("complementary");

  // the page itself, not the sessions drawer
  await expect(app).toHaveAttribute("data-v", "main");
  await expect(shell.getByRole("textbox", { name: "Message" })).toBeVisible();
  await expect(sidebar).toBeHidden();
  await expect(shell.getByRole("button", { name: "Model", exact: true })).toBeVisible();
  await expectNoOverflow(shell);

  // Browse opens the drawer (a second tap closes it and the form comes back)
  await nav.getByRole("button", { name: "Browse" }).click();
  await expect(app).toHaveAttribute("data-v", "list");
  await expect(sidebar).toBeVisible();
  await expect(sidebar.getByRole("button", { name: "Settings" })).toBeVisible();
  await nav.getByRole("button", { name: "Browse" }).click();
  await expect(app).toHaveAttribute("data-v", "main");
  await expect(sidebar).toBeHidden();

  // a session picked in the drawer opens in the main pane and the drawer goes away
  await nav.getByRole("button", { name: "Browse" }).click();
  await sidebar.getByRole("option", { name: /Phone session/ }).click();
  await expect(shell.getByRole("heading", { name: "Phone session" })).toBeVisible();
  await expect(sidebar).toBeHidden();
  await expectNoOverflow(shell);

  await nav.getByRole("button", { name: "Browse" }).click();
  await nav.getByRole("button", { name: "Main" }).click();
  await expect(app).toHaveAttribute("data-v", "main");
});

test("the Recap, the diff and Memory are sheets that fit the screen", async ({ page }) => {
  gitRepo("alpha");
  await login(page);
  writeRun("alpha", "S-1", { task: "Phone sheets", status: "done" });
  await openRun(page, "alpha", "S-1");
  const shell = frame(page);

  const diff = await openDiff(shell);
  await expectModalNoOverflow(diff);
  await diff.getByRole("button", { name: "Close" }).click();
  await expect(diff).toHaveCount(0);

  await showSidebar(shell);
  await shell.getByRole("button", { name: "Memory" }).click();
  const memory = shell.getByRole("dialog", { name: "Memory" });
  await expect(memory).toBeVisible();
  await expectModalNoOverflow(memory);
  await memory.getByRole("button", { name: "Close" }).click();
  await expect(memory).toHaveCount(0);

  await showSidebar(shell);
  await shell.getByRole("button", { name: "All →" }).click();
  await expect(shell.getByRole("region", { name: "Recap" })).toBeVisible();
  await expectNoOverflow(shell);
});
