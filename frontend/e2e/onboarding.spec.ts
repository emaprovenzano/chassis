import { resolve } from "node:path";
import type { Locator, Page } from "@playwright/test";
import {
  bareBackup,
  bundleOf,
  copyOf,
  expect,
  GATEWAY,
  GATEWAY_CONNECTION,
  loginOnly,
  newFolder,
  registerProject,
  removeProjectsUnder,
  resetServer,
  test,
  TMP,
  userMemoryBranch,
  writeConnections,
} from "./fixtures";

/**
 * The first run: its own fresh config per test, the real server, no real agent. Step 1
 * creates or restores the user memory with a progress view, steps 2-4 take the synthetic
 * connection the suite writes, step 5 adds the first project and step 6 opens it.
 */

// The projects these runs add are theirs: the registry is shared by the whole run.
test.afterEach(async ({ page }) => {
  await removeProjectsUnder(page, resolve(TMP, "folders")).catch(
    () => undefined
  );
});

/** One choice of a Models step pair: the agent and then its model. */
async function choose(page: Page, pair: string, model: string): Promise<void> {
  await page.getByRole("button", { name: `${pair}: Agent` }).click();
  await page
    .getByRole("listbox", { name: `${pair}: Agent` })
    .getByRole("option", { name: GATEWAY })
    .click();
  await page.getByRole("button", { name: `${pair}: Model` }).click();
  await page
    .getByRole("listbox", { name: `${pair}: Model` })
    .getByRole("option", { name: model })
    .click();
}

/** Steps 1-4 with a memory from scratch, the synthetic connection and both model pairs. */
async function throughModels(page: Page, wizard: Locator): Promise<void> {
  await wizard.getByRole("button", { name: "Next" }).click();
  await expect(wizard.getByRole("status")).toContainText("Memory created");
  await wizard
    .getByRole("status")
    .getByRole("button", { name: "Next" })
    .click();

  await expect(wizard.getByRole("heading", { name: "You" })).toBeVisible();
  await wizard.getByLabel("What should I call you?").fill("Ada");
  await wizard.getByRole("button", { name: "Next" }).click();

  await expect(wizard.getByRole("heading", { name: "Agents" })).toBeVisible();
  await wizard.getByRole("checkbox", { name: "Claude Code" }).check();
  await wizard.getByRole("button", { name: "Next" }).click();

  await expect(wizard.getByRole("heading", { name: "Models" })).toBeVisible();
  await choose(page, "Conversations", "gw-one");
  await choose(page, "Automatic memory notes", "gw-two");
  await wizard.getByRole("button", { name: "Next" }).click();
  await expect(
    wizard.getByRole("heading", { name: "First project" })
  ).toBeVisible();
}

test("from zero: the memory is created, the steps go on, and the first project opens with the Home listing it", async ({
  page,
  server,
}) => {
  await resetServer(server);
  writeConnections(GATEWAY_CONNECTION);
  await loginOnly(page);
  const wizard = page.getByRole("dialog", { name: "Welcome to chassis" });
  await expect(wizard).toBeVisible();
  await expect(wizard.getByText("Step 1 of 6")).toBeVisible();

  await throughModels(page, wizard);

  // step 5: a new folder, checked, added
  const folder = newFolder("first-project");
  await wizard.getByLabel("Project folder").fill(folder);
  await wizard.getByRole("button", { name: "Check git" }).click();
  await expect(
    wizard.getByRole("status").filter({ hasText: "Git repo found" })
  ).toContainText("Git repo found");
  await wizard.getByRole("button", { name: "Trust" }).click();
  await wizard.getByRole("button", { name: "Add project" }).click();

  // step 6: what was done, then the project opens; the Home lists it at once
  await expect(wizard.getByText("Project first-project added")).toBeVisible();
  await wizard.getByRole("button", { name: "Open the project" }).click();
  await expect(page.locator(".shell__frame:not([hidden])")).toBeVisible();
  await page.getByRole("tab", { name: "Home" }).click();
  await expect(
    page.getByRole("button", { name: /^first-project/ })
  ).toBeVisible();
});

test("with no agent connected the Models step says where to choose one and the run reaches Done", async ({
  page,
  server,
}) => {
  await resetServer(server);
  await loginOnly(page);
  const wizard = page.getByRole("dialog", { name: "Welcome to chassis" });
  await expect(wizard).toBeVisible();

  await wizard.getByRole("button", { name: "Next" }).click();
  await expect(wizard.getByRole("status")).toContainText("Memory created");
  await wizard
    .getByRole("status")
    .getByRole("button", { name: "Next" })
    .click();

  await expect(wizard.getByRole("heading", { name: "You" })).toBeVisible();
  await wizard.getByLabel("What should I call you?").fill("Ada");
  await wizard.getByRole("button", { name: "Next" }).click();

  // nothing to check on the agents step: Next is already the way on
  await expect(wizard.getByRole("heading", { name: "Agents" })).toBeVisible();
  await wizard.getByRole("button", { name: "Next" }).click();

  // step 4 does not block: one line says where the two choices wait
  await expect(wizard.getByRole("heading", { name: "Models" })).toBeVisible();
  await expect(
    wizard.getByText(/choose the agent and the model later in Settings/)
  ).toBeVisible();
  await expect(
    wizard.getByRole("button", { name: "Conversations: Agent" })
  ).toHaveCount(0);
  await wizard.getByRole("button", { name: "Next" }).click();

  await expect(
    wizard.getByRole("heading", { name: "First project" })
  ).toBeVisible();
  await wizard.getByRole("button", { name: "I'll add it later" }).click();

  // step 6 already says there is no agent, and Start closes the onboarding to the projects page
  await expect(wizard.getByText("Step 6 of 6")).toBeVisible();
  await expect(wizard.getByText(/No agent ready yet/)).toBeVisible();
  await wizard.getByRole("button", { name: "Start" }).click();
  await expect(wizard).toBeHidden();
  await expect(page.getByRole("heading", { name: "Projects" })).toBeVisible();
});

test("from zero with a backup repository: the address is checked before the memory is created", async ({
  page,
  server,
}) => {
  await resetServer(server);
  await loginOnly(page);
  const wizard = page.getByRole("dialog", { name: "Welcome to chassis" });
  const backup = bareBackup();

  await wizard.getByRole("textbox", { name: "Backup repository" }).fill(backup);
  await wizard.getByRole("button", { name: "Next" }).click();
  await expect(wizard.getByRole("status")).toContainText("Memory created");

  // the repository is the backup from now on (the real config, not the page's own state)
  const settings = (await (
    await page.request.get("/api/app-settings")
  ).json()) as { memory?: { backup?: string } };
  expect(settings.memory?.backup).toBe(backup);
});

test("a wrong backup address stops the step and Try again brings the form back with the address", async ({
  page,
  server,
}) => {
  await resetServer(server);
  await loginOnly(page);
  const wizard = page.getByRole("dialog", { name: "Welcome to chassis" });
  const missing = `${newFolder("not-a-backup")}-missing.git`;

  await wizard
    .getByRole("textbox", { name: "Backup repository" })
    .fill(missing);
  await wizard.getByRole("button", { name: "Next" }).click();
  const failure = wizard.getByRole("alert");
  await expect(failure).toContainText(
    "No repository at this address. Check the address."
  );

  await wizard.getByRole("button", { name: "Try again" }).click();
  await expect(
    wizard.getByRole("textbox", { name: "Backup repository" })
  ).toHaveValue(missing);
});

test("restoring the user memory from a backup repository goes on to the You step with its name", async ({
  page,
  server,
}) => {
  await resetServer(server);
  await loginOnly(page);
  const wizard = page.getByRole("dialog", { name: "Welcome to chassis" });
  const backup = bareBackup();
  userMemoryBranch(backup, { name: "Grace" });

  await wizard.getByRole("tab", { name: "Yes, restore it" }).click();
  await wizard.getByRole("textbox", { name: "Backup repository" }).fill(backup);
  await wizard.getByRole("button", { name: "Search" }).click();
  await expect(wizard.getByText("User memory", { exact: true })).toBeVisible();
  await wizard.getByRole("button", { name: "Restore and continue" }).click();
  await expect(wizard.getByRole("status")).toContainText(
    "User memory restored."
  );
  await wizard
    .getByRole("status")
    .getByRole("button", { name: "Next" })
    .click();

  await expect(wizard.getByRole("heading", { name: "You" })).toBeVisible();
  await expect(wizard.getByLabel("What should I call you?")).toHaveValue(
    "Grace"
  );
});

test("restoring the user memory from a .bundle file", async ({
  page,
  server,
}) => {
  await resetServer(server);
  await loginOnly(page);
  const wizard = page.getByRole("dialog", { name: "Welcome to chassis" });
  const backup = bareBackup();
  userMemoryBranch(backup, { name: "Grace" });
  const bundle = bundleOf(backup);

  await wizard.getByRole("tab", { name: "Yes, restore it" }).click();
  await wizard.getByRole("radio", { name: /^From a backup file/ }).check();
  await wizard.getByRole("textbox", { name: "Backup file" }).fill(bundle);
  await wizard.getByRole("button", { name: "Search" }).click();
  await expect(wizard.getByText("User memory", { exact: true })).toBeVisible();
  await wizard.getByRole("button", { name: "Restore and continue" }).click();
  await expect(wizard.getByRole("status")).toContainText(
    "User memory restored."
  );
});

test("the project step adds a new folder, and a copy of a registered project asks for a name of its own", async ({
  page,
  server,
}) => {
  await resetServer(server);
  writeConnections(GATEWAY_CONNECTION);
  await loginOnly(page);
  await registerProject(page, "alpha");
  const wizard = page.getByRole("dialog", { name: "Welcome to chassis" });
  await throughModels(page, wizard);

  const copy = copyOf("alpha", "alpha-copy");
  await wizard.getByLabel("Project folder").fill(copy);
  await wizard.getByRole("button", { name: "Check git" }).click();
  await expect(
    wizard.getByText("A project already exists with this memory (alpha).")
  ).toBeVisible();

  // the name of the original is refused; its copy's own name is fine
  const name = wizard.getByLabel("Project name");
  await expect(name).toHaveValue("alpha-copy");
  await name.fill("alpha");
  await expect(
    wizard.getByText("This name belongs to another project.")
  ).toBeVisible();
  await expect(
    wizard.getByRole("button", { name: "Add project" })
  ).toBeDisabled();
  await name.fill("alpha-copy");
  await wizard.getByRole("button", { name: "Trust" }).click();
  await wizard.getByRole("button", { name: "Add project" }).click();
  await expect(wizard.getByText("Project alpha-copy added")).toBeVisible();
});
