import { execFileSync } from "node:child_process";
import { mkdirSync, rmSync } from "node:fs";
import type { Locator, Page } from "@playwright/test";
import {
  expect,
  expectModalNoOverflow,
  expectNoOverflow,
  gitRepo,
  openDiff,
  login,
  openHome,
  openRun,
  showSidebar,
  TMP,
  test,
  writeRun,
  writeTodo,
} from "./fixtures";

/** Nothing scrolls sideways, at a desktop and at a phone size: the add-project steps and the main screens. */

const SIZES = [
  { width: 1440, height: 900 },
  { width: 390, height: 844 },
];

/** What sticks out of a modal: its own scroll width and any descendant beyond its box. */
async function stickingOut(page: Page, what: string): Promise<string[]> {
  return page.evaluate((label) => {
    const bad: string[] = [];
    const root = document.documentElement;
    if (root.scrollWidth > root.clientWidth) {
      bad.push(`${label}: page ${root.scrollWidth} > ${root.clientWidth}`);
    }
    document.querySelectorAll(".modal, .modal__body").forEach((scope) => {
      if (scope.scrollWidth > scope.clientWidth + 1) {
        bad.push(
          `${label}: ${scope.className} ${scope.scrollWidth} > ${scope.clientWidth}`
        );
      }
      const box = scope.getBoundingClientRect();
      scope.querySelectorAll("*").forEach((element) => {
        const rect = element.getBoundingClientRect();
        if (
          rect.width > 0 &&
          (rect.right > box.right + 1 || rect.left < box.left - 1)
        ) {
          bad.push(
            `${label}: <${element.tagName.toLowerCase()} class="${element.className}"> sticks out`
          );
        }
      });
    });
    return bad.slice(0, 8);
  }, what);
}

for (const size of SIZES) {
  test(`the add-project steps fit at ${size.width}px, with a very long path`, async ({
    page,
  }) => {
    await page.setViewportSize(size);
    await login(page);
    await page.goto("/add");
    const dialog = page.getByRole("dialog", { name: "Add project" });
    const found: string[] = [...(await stickingOut(page, "step 1"))];

    const folder = dialog.getByLabel("Project folder");
    await folder.fill("/home/someone/" + "a-very-long-folder-name-".repeat(6));
    await dialog.getByRole("button", { name: "Check git" }).click();
    await expect(dialog.getByRole("alert")).toBeVisible();
    found.push(...(await stickingOut(page, "step 1 error")));

    // A real folder to go on with: a fresh repo with a long path. (A synthetic project is already
    // added, and the wizard has no way on for a folder it refuses as a duplicate.)
    const fresh = `${TMP}/${"a-very-long-folder-name-".repeat(6)}`;
    rmSync(fresh, { recursive: true, force: true });
    mkdirSync(fresh, { recursive: true });
    execFileSync("git", ["-C", fresh, "init", "-q", "-b", "main"], {
      stdio: "ignore",
    });
    await folder.fill(fresh);
    await dialog.getByRole("button", { name: "Check git" }).click();
    await expect(dialog.getByRole("status")).toBeVisible();
    found.push(...(await stickingOut(page, "step 1 ready")));
    // the number of steps follows the project: go on to the confirmation, measuring each screen
    for (
      let screen = 2;
      await dialog.getByRole("button", { name: /Next/ }).count();
      screen++
    ) {
      await dialog.getByRole("button", { name: /Next/ }).click();
      found.push(...(await stickingOut(page, `step ${screen}`)));
    }
    // the trust step has no Next: pick a choice to reach the confirmation
    const trust = dialog.getByRole("button", { name: "Trust", exact: true });
    if ((await trust.count()) > 0) {
      await trust.click();
    }
    await expect(
      dialog.getByRole("button", { name: /Apply and add|^Add$/ })
    ).toBeVisible();
    expect(found).toEqual([]);
  });

  test(`the main screens fit at ${size.width}px`, async ({ page }) => {
    await page.setViewportSize(size);
    gitRepo("alpha");
    const shell = await openHome(page, "alpha", () =>
      writeTodo(
        "alpha",
        "t1",
        "A todo with a rather long title that has to wrap and never push the page sideways"
      )
    );
    const modal = async (name: string, close: Locator) => {
      const dialog = shell.getByRole("dialog", { name });
      await expect(dialog).toBeVisible();
      await expectModalNoOverflow(dialog);
      await close.click();
      await expect(dialog).toHaveCount(0);
    };

    // project home and the todo page
    await expectNoOverflow(shell, "the project home");
    await shell.getByRole("button", { name: "All todos →" }).click();
    await expect(shell.getByRole("region", { name: "Todo" })).toBeVisible();
    await expectNoOverflow(shell, "the todo page");

    // a chat with a long tool row, its repo card and its diff
    writeRun("alpha", "S-1", { task: "A chat", status: "done" });
    await openRun(page, "alpha", "S-1");
    await expectNoOverflow(shell, "the chat");
    const diff = await openDiff(shell);
    await modal("Diff", diff.getByRole("button", { name: "Close" }));

    // Memory and the Recap
    await showSidebar(shell);
    await shell.getByRole("button", { name: "Memory" }).click();
    await modal(
      "Memory",
      shell
        .getByRole("dialog", { name: "Memory" })
        .getByRole("button", { name: "Close" })
    );
    await showSidebar(shell);
    await shell.getByRole("button", { name: "All →" }).click();
    await expect(shell.getByRole("region", { name: "Recap" })).toBeVisible();
    await expectNoOverflow(shell, "the Recap");

    // the projects home outside the project
    await page.goto("/");
    await expectNoOverflow(page, "the projects home");
  });
}
