import {
  expect,
  expectNoOverflow,
  frame,
  login,
  openHome,
  openProject,
  projectId,
  test,
  writeRun,
} from "./fixtures";

/** The harness itself: the server answers, the shell renders, a synthetic run reaches the UI. */
test("the three projects, the sidebar of an open project and a synthetic run", async ({
  page,
}) => {
  await login(page);
  await expect(page.getByRole("heading", { name: "Projects" })).toBeVisible();
  for (const name of ["alpha", "beta", "gamma"]) {
    await expect(page.getByText(name, { exact: true }).first()).toBeVisible();
  }

  // a synthetic run written now is in the sidebar when the project opens
  writeRun("alpha", "W-1", { task: "S-00004a", status: "idle", live: true });
  const id = await openProject(page, "alpha");
  expect(id).toMatch(/^alpha-/);
  const shell = frame(page);
  await expect(shell.getByRole("region", { name: "New session" })).toBeVisible();
  await expectNoOverflow(shell);

  // the sidebar: Sessions | Files, and the footer with usage, Memory and Settings
  await expect(shell.getByRole("tab", { name: "Sessions" })).toHaveAttribute(
    "aria-selected",
    "true"
  );
  await expect(shell.getByRole("tab", { name: "Files" })).toBeVisible();
  await expect(shell.getByRole("button", { name: /^Open usage/ })).toBeVisible();
  await expect(shell.getByRole("button", { name: "Memory" })).toBeVisible();
  await expect(shell.getByRole("button", { name: "Settings" })).toBeVisible();
  await expect(shell.getByRole("option", { name: /S-00004a/ })).toBeVisible();
});

test("a deep link opens the run in the frame and keeps its path", async ({
  page,
}) => {
  writeRun("alpha", "S-1", { task: "S-00010", status: "idle" });
  await login(page);
  const id = await projectId(page, "alpha");
  await page.goto(`/p/${id}/s/S-1`);

  await expect(frame(page).getByRole("heading", { name: "S-00010" })).toBeVisible();
  expect(new URL(page.url()).pathname).toBe(`/p/${id}/s/S-1`);
});

test("the Files tab lists the project", async ({ page }) => {
  const shell = await openHome(page);
  await shell.getByRole("tab", { name: "Files" }).click();
  await expect(shell.getByText("README.md")).toBeVisible();
});
