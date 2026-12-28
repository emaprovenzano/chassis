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

/**
 * The sidebar's Sessions tab and the Recap: "Your turn" must show when a session ends its turn and
 * the user has not looked at it (the chip on the row and the badge on the project tab, gone once
 * read), orchestrators and workers are grouped, and the Recap pages and renames.
 */

const WAITING = {
  task: "S-00010",
  status: "idle",
  awaiting: true,
  seq: 7,
  live: true,
} as const;

const tabBadge = (page: import("@playwright/test").Page) =>
  page.getByRole("tab", { name: /alpha/ }).getByLabel(/need you/);

test("a session waiting for the user shows the chip and the tab badge; opening it reads it", async ({
  page,
}) => {
  await login(page);
  // after the server is up: a run written before its first session call would be restored (closed)
  writeRun("alpha", "S-1", WAITING);
  await openProject(page, "alpha");
  const shell = frame(page);
  await expectNoOverflow(shell);

  await expect(
    shell.getByRole("option", { name: /S-00010/ }).getByText("Your turn")
  ).toBeVisible();
  await expect(tabBadge(page)).toBeVisible();

  await shell.getByRole("option", { name: /S-00010/ }).click();
  await expect(shell.getByRole("heading", { name: "S-00010" })).toBeVisible();
  await expect(shell.getByText("Your turn")).toHaveCount(0);
  await expect(tabBadge(page)).toHaveCount(0);
});

test("a new turn end brings the chip back", async ({ page }) => {
  await login(page);
  writeRun("alpha", "S-1", WAITING);
  const id = await projectId(page, "alpha");
  await page.goto(`/p/${id}/s/S-1`); // opened once: the first turn is read
  await expect(
    frame(page).getByRole("heading", { name: "S-00010" })
  ).toBeVisible();
  await expect(frame(page).getByText("Your turn")).toHaveCount(0);

  // the agent answers again while the user is elsewhere: one more turn in the log
  await page.goto("/");
  writeRun("alpha", "S-1", {
    task: "S-00010",
    status: "idle",
    live: true,
    appendTurn: true,
  });
  await page.goto(`/p/${id}`);

  await expect(
    frame(page).getByRole("option", { name: /S-00010/ }).getByText("Your turn")
  ).toBeVisible();
  await expect(tabBadge(page)).toBeVisible();
});

test("a closed session never asks for the user, and Mark as read clears the chip without opening", async ({
  page,
}) => {
  // Neither a restored session (idle, no engine) nor a finished one: their turn is over for good.
  writeRun("alpha", "S-1", { task: "S-00010", status: "idle" });
  writeRun("alpha", "S-2", { task: "S-00011", status: "done" });
  await login(page);
  await openProject(page, "alpha");
  const shell = frame(page);
  await expect(shell.getByRole("option", { name: /S-00010/ })).toBeVisible();
  await expect(shell.getByRole("option", { name: /S-00011/ })).toBeVisible();
  await expect(shell.getByText("Your turn")).toHaveCount(0);
  await expect(tabBadge(page)).toHaveCount(0);

  writeRun("alpha", "S-3", { ...WAITING, task: "S-00012" });
  await expect(shell.getByText("Your turn")).toBeVisible();
  await shell.getByRole("option", { name: /S-00012/ }).click({ button: "right" });
  await shell.getByRole("menuitem", { name: "Mark as read" }).click();
  await expect(shell.getByText("Your turn")).toHaveCount(0);
  expect(page.url()).not.toContain("/s/S-3"); // nothing was opened
});

test("the sidebar groups orchestrators and workers started by hand", async ({
  page,
}) => {
  const shell = await openHome(page, "alpha", () => {
    writeRun("alpha", "O-1", {
      task: "Plan the release",
      status: "idle",
      live: true,
    });
    writeRun("alpha", "W-1", {
      task: "Fix the build",
      status: "idle",
      live: true,
      role: "code",
    });
  });

  await expect(shell.getByText("Lead · 1")).toBeVisible();
  await expect(shell.getByText("Worker · 1")).toBeVisible();
  await expect(shell.getByText("Recent", { exact: true })).toBeVisible(); // bottom of the sidebar
  await expect(
    shell.getByRole("option", { name: /Plan the release/ })
  ).toBeVisible();
  await expect(
    shell.getByRole("option", { name: /Fix the build/ })
  ).toBeVisible();
});

test("the Recap lists orchestrators with their workers, pages, filters and renames", async ({
  page,
  server,
}) => {
  // 13 orchestrators: the Recap shows 12 a page. One of them owns a worker.
  const shell = await openHome(page, "alpha", async () => {
    for (let index = 1; index <= 13; index += 1) {
      writeRun("alpha", `O-${index}`, {
        task: `Orch ${String(index).padStart(2, "0")}`,
        status: "idle",
      });
    }
    writeRun("alpha", "W-1", {
      task: "Worker one",
      status: "idle",
      role: "code",
      parent: "O-1",
    });
    // only a session the server knows can be renamed: it restores the unfinished runs at start
    await server.restart();
  });

  await shell.getByRole("button", { name: "All →" }).click();
  const recap = shell.getByRole("region", { name: "Recap" });
  await expect(recap).toBeVisible();
  await expectNoOverflow(shell);

  const orchestrators = recap.getByRole("button", { name: /^Orch \d\d/ });
  await expect(orchestrators).toHaveCount(12);
  await expect(recap.getByText("Page 1 of 2")).toBeVisible();
  await recap.getByRole("button", { name: "Next" }).click();
  await expect(recap.getByText("Page 2 of 2")).toBeVisible();
  await expect(orchestrators).toHaveCount(1);
  await recap.getByRole("button", { name: "Previous" }).click();

  // the filter finds the one with the worker; its sub-shell opens under it
  await recap.getByRole("textbox", { name: "Filter sessions" }).fill("Orch 01");
  await expect(orchestrators).toHaveCount(1);
  await expect(recap.getByText("1 sub-shells")).toBeVisible();
  await recap.getByRole("button", { name: "Expand Orch 01" }).click();
  await expect(
    recap.getByRole("button", { name: /^Worker one/ })
  ).toBeVisible();

  // rename in place: Enter saves
  await recap.getByRole("button", { name: "Rename Worker one" }).click();
  const input = recap.getByRole("textbox", { name: "Rename Worker one" });
  await input.fill("Worker renamed");
  await input.press("Enter");
  await expect(
    recap.getByRole("button", { name: /^Worker renamed/ })
  ).toBeVisible();

  // Back returns to the project home
  await recap.getByRole("button", { name: "Back" }).click();
  await expect(
    shell.getByRole("region", { name: "New session" })
  ).toBeVisible();
});
