import { expect, expectNoOverflow, openHome, test } from "./fixtures";

/**
 * The window must notice a dead server and a server that is back. The health poll that used to do
 * it is gone (an idle window must not poll): the event stream's error is the signal, and while it
 * is down a probe runs until the server answers. The alert dialog is what the user sees.
 */
test("the window says the connection is lost when the server stops and recovers when it is back", async ({
  page,
  server,
}) => {
  const shell = await openHome(page);
  await expectNoOverflow(shell);
  await expect(shell.getByRole("alertdialog")).toHaveCount(0);
  // the project name is known before the outage, and going offline must not replace it
  await expect(shell.getByRole("region", { name: "New session" })).toContainText("alpha");

  await server.stop();

  const lost = shell.getByRole("alertdialog", { name: "Connection lost" });
  await expect(lost).toBeVisible({ timeout: 15_000 });
  await expect(lost).toContainText("Reconnecting automatically");
  await expect(shell.getByRole("region", { name: "New session" })).toContainText("alpha");

  await server.start({ build: false });

  await expect(shell.getByRole("alertdialog")).toHaveCount(0, { timeout: 30_000 });
  await expect(shell.getByRole("region", { name: "New session" })).toBeVisible();
});
