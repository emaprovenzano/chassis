import {
  expect,
  frame,
  login,
  openHome,
  projectId,
  test,
  writeRun,
} from "./fixtures";

/**
 * The session you had open comes back after F5, also after switching project tab, and a deep link
 * opens it; Back goes back. These failed in the user's browser before the router rework.
 */

test("F5 keeps the open session and the project home", async ({ page }) => {
  writeRun("alpha", "S-1", { task: "S-00010", status: "idle" });
  await login(page);
  const id = await projectId(page, "alpha");
  await page.goto(`/p/${id}/s/S-1`);
  await expect(frame(page).getByRole("heading", { name: "S-00010" })).toBeVisible();

  await page.reload();

  await expect(frame(page).getByRole("heading", { name: "S-00010" })).toBeVisible();
  expect(page.url()).toContain("/s/S-1");

  await page.goto(`/p/${id}`);
  await expect(
    frame(page).getByRole("region", { name: "New session" })
  ).toBeVisible();
  await page.reload();
  await expect(
    frame(page).getByRole("region", { name: "New session" })
  ).toBeVisible();
});

test("a second project tab survives F5, and a URL of another project switches to its tab", async ({
  page,
}) => {
  writeRun("alpha", "S-1", { task: "S-00010", status: "idle" });
  writeRun("beta", "S-2", { task: "S-00011", status: "idle" });
  await login(page);
  const alpha = await projectId(page, "alpha");
  const beta = await projectId(page, "beta");

  await page.goto(`/p/${alpha}/s/S-1`);
  await expect(frame(page).getByRole("heading", { name: "S-00010" })).toBeVisible();

  // a second tab from the switcher, then back to the first: the URL follows both
  await page.getByRole("button", { name: /Projects/ }).click();
  await page.getByRole("menuitem", { name: "beta" }).click();
  await expect(page.getByRole("tab", { name: "beta" })).toBeVisible();
  await page.getByRole("tab", { name: "alpha" }).click();
  await expect(frame(page).getByRole("heading", { name: "S-00010" })).toBeVisible();
  expect(page.url()).toContain(`/p/${alpha}/s/S-1`);

  await page.reload();

  await expect(frame(page).getByRole("heading", { name: "S-00010" })).toBeVisible();
  expect(page.url()).toContain(`/p/${alpha}/s/S-1`);
  await expect(page.getByRole("tab", { name: "beta" })).toHaveCount(1);

  await page.goto(`/p/${beta}/s/S-2`);
  await expect(frame(page).getByRole("heading", { name: "S-00011" })).toBeVisible();
  await expect(page.getByRole("tab", { name: "alpha" })).toHaveCount(1);
});

test("Back returns to the previous session, inside the frame and between shell links", async ({
  page,
}) => {
  writeRun("alpha", "S-1", { task: "S-00010", status: "idle" });
  writeRun("alpha", "S-3", { task: "S-00012", status: "idle" });
  writeRun("beta", "S-2", { task: "S-00011", status: "idle" });
  await login(page);
  const alpha = await projectId(page, "alpha");
  const beta = await projectId(page, "beta");
  await page.goto(`/p/${alpha}/s/S-1`);
  await expect(frame(page).getByRole("heading", { name: "S-00010" })).toBeVisible();

  const handle = page.frames().find((item) => item.url().includes("/s/S-1"));
  expect(handle).toBeTruthy();
  const entries = await handle!.evaluate(() => window.history.length);

  // A click inside the frame navigates the frame's history; the top URL follows it.
  await frame(page).getByRole("option", { name: /S-00012/ }).click();
  await expect(frame(page).getByRole("heading", { name: "S-00012" })).toBeVisible();
  await expect(page).toHaveURL(/\/s\/S-3/);
  // The frame must have navigated before Back has anywhere to go.
  await expect
    .poll(() => handle!.evaluate(() => window.history.length))
    .toBeGreaterThan(entries);

  await handle!.evaluate(() => window.history.back());
  await expect(page).toHaveURL(/\/s\/S-1/);
  await expect(frame(page).getByRole("heading", { name: "S-00010" })).toBeVisible();

  // two links typed in the shell: Back returns to the first
  await page.goto(`/p/${beta}/s/S-2`);
  await expect(frame(page).getByRole("heading", { name: "S-00011" })).toBeVisible();
  await page.goBack();
  await expect(page).toHaveURL(new RegExp(`/p/${alpha}/s/S-1`));
  await expect(frame(page).getByRole("heading", { name: "S-00010" })).toBeVisible();
});

test("a session that does not exist says so instead of showing the form", async ({
  page,
}) => {
  const shell = await openHome(page);
  const id = await projectId(page, "alpha");
  await page.goto(`/p/${id}/s/nope`);
  await expect(shell.getByText("Session not found")).toBeVisible();
});
