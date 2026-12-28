import {
  existsSync,
  mkdirSync,
  readFileSync,
  readdirSync,
  renameSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { resolve } from "node:path";
import type { Locator, Page } from "@playwright/test";
import {
  copyOf,
  expect,
  login,
  newFolder,
  projectPath,
  projects,
  registryFile,
  removeProjectsUnder,
  test,
  TMP,
  writeRun,
} from "./fixtures";

/**
 * Adding a project from the Home dialog: the steps and the plan tree, a
 * folder added twice, a copied folder that becomes a project of its own, and a moved folder whose
 * registry entry follows only when the folder is added again.
 */

// The projects these tests register are theirs: the registry is shared by the whole run.
test.afterEach(async ({ page }) => {
  await removeProjectsUnder(page, resolve(TMP, "folders")).catch(
    () => undefined
  );
});

const dialogOf = (page: Page): Locator =>
  page.getByRole("dialog", { name: "Add project" });

/** The plan tree has no role of its own: its class is the only handle. Its rows are
 *  nested lists, so only the first one holds the whole tree. */
const planTree = (dialog: Locator): Locator =>
  dialog.locator(".add-tree").first();

async function addFolder(
  page: Page,
  dialog: Locator,
  folder: string
): Promise<void> {
  await dialog.getByLabel("Project folder").fill(folder);
  await dialog.getByRole("button", { name: "Check git" }).click();
}

/** The trust step has no Next: the choice is its own two buttons. */
async function chooseTrust(dialog: Locator): Promise<void> {
  const trust = dialog.getByRole("button", { name: "Trust", exact: true });
  if ((await trust.count()) > 0) {
    await trust.click();
  }
}

/** Fill the confirm step's name (a copy), then add: the last step of every wizard path. */
async function confirmAdd(dialog: Locator): Promise<void> {
  await chooseTrust(dialog);
  await dialog.getByRole("button", { name: /Apply and add|^Add$/ }).click();
  await expect(dialog.getByText(/is ready/)).toBeVisible();
}

test("a new folder: the plan tree, the steps, and the Home at once", async ({
  page,
}) => {
  await login(page);
  const folder = newFolder("add-new");

  await page.goto("/add");
  const dialog = dialogOf(page);
  await addFolder(page, dialog, folder);

  // step 1: what chassis found there
  await expect(dialog.getByRole("status")).toContainText("Git repo found:");
  await dialog.getByRole("button", { name: "Next" }).click();

  // step 2: the git rules and checks, with the plan's defaults
  await expect(
    dialog.getByRole("heading", { name: "Git conventions" })
  ).toBeVisible();
  await dialog.getByRole("button", { name: "Next" }).click();
  await chooseTrust(dialog);

  // the confirmation: the plan tree lists the memory and the agent files
  await expect(dialog.getByRole("heading", { name: "Confirm" })).toBeVisible();
  const tree = planTree(dialog);
  await expect(tree).toContainText(".chassis/");
  await expect(tree).toContainText("CLAUDE.md");
  await expect(tree).toContainText(".mcp.json");
  await confirmAdd(dialog);

  // the project opens; the Home lists it at once, no reload and no poll
  await dialog.getByRole("button", { name: "Open project" }).click();
  await page.getByRole("tab", { name: "Home" }).click();
  await expect(page.getByRole("button", { name: /^add-new/ })).toBeVisible();
});

test("the same path again says Already added and offers no way on", async ({
  page,
}) => {
  await login(page);
  const folder = newFolder("add-again");
  const added = await page.request.post("/api/projects", {
    data: { path: folder, trusted: true },
  });
  expect(added.ok()).toBeTruthy();

  await page.goto("/add");
  const dialog = dialogOf(page);
  await addFolder(page, dialog, folder);
  await expect(dialog.getByText("Already added: add-again")).toBeVisible();
  await expect(dialog.getByRole("button", { name: "Next" })).toBeDisabled();
});

test("a copied folder: the check writes nothing, the notice, the same name refused, then a project of its own", async ({
  page,
}) => {
  await login(page);
  // a session history in the original memory: the copy must not carry it
  const history = resolve(
    projectPath("alpha"),
    ".chassis",
    "history",
    "sessions",
    "run-1"
  );
  mkdirSync(history, { recursive: true });
  writeFileSync(resolve(history, "session.json"), "{}\n");
  writeRun("alpha", "R-1", { status: "done" });

  const copy = copyOf("alpha", "alpha-copy");
  const registryBefore = readFileSync(registryFile(), "utf-8");

  await page.goto("/add");
  const dialog = dialogOf(page);
  await addFolder(page, dialog, copy);
  await expect(dialog.getByRole("status")).toContainText(
    "Already set up with chassis"
  );

  // checking a copy never writes the registry
  expect(readFileSync(registryFile(), "utf-8")).toBe(registryBefore);

  // the confirmation carries the copy notice and the name of its own
  await dialog.getByRole("button", { name: "Next" }).click();
  await chooseTrust(dialog);
  await expect(
    dialog.getByText("A project already exists with this memory (alpha).")
  ).toBeVisible();
  const name = dialog.getByLabel("Project name");
  await expect(name).toHaveValue("alpha-copy");
  await name.fill("alpha");
  await expect(
    dialog.getByText("This name belongs to another project.")
  ).toBeVisible();
  await expect(
    dialog.getByRole("button", { name: /Apply and add|^Add$/ })
  ).toBeDisabled();
  await name.fill("alpha-copy");
  await confirmAdd(dialog);

  // its own memory id, no session history, and the original is untouched
  const original = readFileSync(
    resolve(projectPath("alpha"), ".chassis", "chassis.toml"),
    "utf-8"
  );
  const copied = readFileSync(
    resolve(copy, ".chassis", "chassis.toml"),
    "utf-8"
  );
  expect(original).toContain("a1a1a1a1-0000-4000-8000-00000000000a");
  expect(copied).not.toContain("a1a1a1a1-0000-4000-8000-00000000000a");
  const copiedSessions = resolve(copy, ".chassis", "history", "sessions");
  expect(existsSync(copiedSessions) ? readdirSync(copiedSessions) : []).toEqual(
    []
  );
  expect(existsSync(history)).toBe(true);

  const list = await projects(page);
  const originalEntry = list.find((item) => item.name === "alpha");
  const copyEntry = list.find((item) => item.name === "alpha-copy");
  expect(originalEntry?.path).toBe(projectPath("alpha"));
  expect(copyEntry?.path).toBe(copy);
  expect(copyEntry?.id).not.toBe(originalEntry?.id);
});

test("a moved folder: the registry follows it only after it is added again", async ({
  page,
}) => {
  await login(page);
  const folder = newFolder("beta-to-move");
  expect(
    (
      await page.request.post("/api/projects", {
        data: { path: folder, trusted: true },
      })
    ).ok()
  ).toBe(true);
  const before = (await projects(page)).find((item) => item.path === folder);
  expect(before).toBeTruthy();
  const movedTo = resolve(TMP, "folders", "beta-moved");
  rmSync(movedTo, { recursive: true, force: true });
  renameSync(folder, movedTo);

  // reading the registry never follows the folder by itself
  expect(
    (await projects(page)).find((item) => item.id === before!.id)?.path
  ).toBe(before!.path);

  await page.goto("/add");
  const dialog = dialogOf(page);
  await addFolder(page, dialog, movedTo);
  await expect(dialog.getByRole("status")).toContainText(
    "Already set up with chassis"
  );
  await dialog.getByRole("button", { name: "Next" }).click();
  expect(
    (await projects(page)).find((item) => item.id === before!.id)?.path
  ).toBe(before!.path);
  await confirmAdd(dialog);

  const after = (await projects(page)).find((item) => item.id === before!.id);
  expect(after?.path).toBe(movedTo);
});
