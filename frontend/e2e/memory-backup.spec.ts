import { readFileSync } from "node:fs";
import { join, resolve } from "node:path";
import type { Locator, Page } from "@playwright/test";
import {
  appConfigFile,
  bareBackup,
  branches,
  bundleOf,
  expect,
  frame,
  login,
  newFolder,
  openHome,
  openSection,
  openSettings,
  projectMemoryBranch,
  removeProjectsUnder,
  seedProjectMemory,
  test,
  TMP,
  userMemoryBranch,
  userMemoryFile,
} from "./fixtures";

/**
 * Settings › Memory: the backup repository saved and checked, the push mode,
 * a back-up now, the user memory restored from the repository and from a `.bundle`, and a project
 * memory imported with the `before-import` branch it leaves behind. Bare repositories and bundles
 * live under `e2e/.tmp`: never a real remote.
 */

// The projects this file registers are its own: the registry is shared by the whole run.
test.afterEach(async ({ page }) => {
  await removeProjectsUnder(page, resolve(TMP, "folders")).catch(
    () => undefined
  );
});

const memoryOf = async (page: Page): Promise<Locator> => {
  const settings = await openSettings(page);
  await openSection(settings, "Memory");
  return settings;
};

test("the backup address is saved and checked, and the push mode is kept after a reload", async ({
  page,
}) => {
  await openHome(page);
  const settings = await memoryOf(page);
  const backup = bareBackup();

  await settings
    .getByRole("textbox", { name: "Backup repository" })
    .fill(backup);
  await settings.getByRole("button", { name: "Save and back up" }).click();
  // The address is saved only if the server reached it first (the check runs before the save):
  // the field is the read-only one now, and the file holds the address.
  await expect(
    settings.getByRole("textbox", { name: "Backup repository" })
  ).toHaveValue(backup);
  expect(readFileSync(appConfigFile(), "utf-8")).toContain(
    `backup = "${backup}"`
  );

  // the push mode: saved in the settings, and still there after a reload
  await settings.getByRole("button", { name: "When", exact: true }).click();
  await frame(page)
    .getByRole("listbox", { name: "When" })
    .getByRole("option", { name: "When chassis closes" })
    .click();
  await settings.getByRole("button", { name: "Save", exact: true }).click();
  await expect(settings.getByText("Saved", { exact: true })).toBeVisible();
  expect(readFileSync(appConfigFile(), "utf-8")).toMatch(
    /\[memory\][\s\S]*push = "on-stop"/
  );

  await page.reload();
  const again = await memoryOf(page);
  await expect(
    again.getByRole("button", { name: "When", exact: true })
  ).toContainText("When chassis closes");
});

test("Back up now pushes every memory to the repository", async ({ page }) => {
  await openHome(page);
  const backup = bareBackup();
  await page.request.put("/api/app-settings", {
    data: { memory: { backup } },
  });

  const settings = await memoryOf(page);
  await settings.getByRole("button", { name: "Back up now" }).click();

  // the push runs in the background of the section: wait on the repository, not on a label
  await expect.poll(() => branches(backup)).toContain("user");
  expect(branches(backup).some((branch) => branch.startsWith("project/"))).toBe(
    true
  );
});

test("the user memory is restored from the backup repository", async ({
  page,
}) => {
  await openHome(page);
  const backup = bareBackup();
  userMemoryBranch(backup, { name: "Grace" });

  const settings = await memoryOf(page);
  await settings.getByRole("button", { name: "Restore…" }).click();
  const dialog = frame(page).getByRole("dialog", { name: "Restore memory" });
  await expect(dialog).toBeVisible();
  await dialog.getByRole("textbox", { name: "Backup repository" }).fill(backup);
  await dialog.getByRole("button", { name: "Search" }).click();
  await expect(dialog.getByText("User memory", { exact: true })).toBeVisible();
  await dialog.getByRole("button", { name: "Restore", exact: true }).click();
  await expect(dialog.getByText("Restore complete")).toBeVisible();
  await expect(dialog.getByText("User memory restored.")).toBeVisible();

  expect(readFileSync(userMemoryFile("profile.md"), "utf-8")).toContain(
    "Name: Grace"
  );
});

test("the user memory is restored from a .bundle file", async ({ page }) => {
  await openHome(page);
  const backup = bareBackup();
  userMemoryBranch(backup, { name: "Grace" });
  const bundle = bundleOf(backup);

  const settings = await memoryOf(page);
  await settings.getByRole("button", { name: "Restore…" }).click();
  const dialog = frame(page).getByRole("dialog", { name: "Restore memory" });
  await dialog.getByRole("radio", { name: /^From a backup file/ }).check();
  await dialog.getByRole("textbox", { name: "Backup file" }).fill(bundle);
  await dialog.getByRole("button", { name: "Search" }).click();
  await expect(dialog.getByText("User memory", { exact: true })).toBeVisible();
  await dialog.getByRole("button", { name: "Restore", exact: true }).click();
  await expect(dialog.getByText("Restore complete")).toBeVisible();

  expect(readFileSync(userMemoryFile("profile.md"), "utf-8")).toContain(
    "Name: Grace"
  );
});

test("a project memory is imported from the backup, with its before-import branch", async ({
  page,
}) => {
  await login(page);
  const target = newFolder("import-target");
  expect(
    (
      await page.request.post("/api/projects", {
        data: { path: target, trusted: true },
      })
    ).ok()
  ).toBe(true);
  seedProjectMemory(target);
  const backup = bareBackup();
  projectMemoryBranch(backup, { id: "imported-0001", name: "Imported Shop" });
  await page.request.put("/api/app-settings", {
    data: { memory: { backup } },
  });

  await openHome(page, "import-target");
  const settings = await openSettings(page);
  await openSection(settings, "Project");
  await settings.getByRole("button", { name: "Import memory" }).click();
  await frame(page)
    .getByRole("listbox", { name: "Import memory" })
    .getByRole("option", { name: /^Imported Shop/ })
    .click();
  await settings.getByRole("button", { name: "Import", exact: true }).click();

  // the project memory has content: the replacement is confirmed first
  const confirm = frame(page).getByRole("alertdialog");
  await expect(confirm).toContainText("Replace this project's memory?");
  await confirm.getByRole("button", { name: "Replace" }).click();
  await expect(frame(page).getByText("Memory imported")).toBeVisible();

  const memory = join(target, ".chassis");
  const kept = branches(memory).filter((branch) =>
    branch.startsWith("before-import-")
  );
  expect(kept).toHaveLength(1);
  expect(readFileSync(join(memory, "chassis.toml"), "utf-8")).toContain(
    "imported-0001"
  );
});
