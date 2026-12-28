import type { Locator, Page } from "@playwright/test";
import {
  expect,
  expectModalNoOverflow,
  expectNoOverflow,
  frame,
  openHome,
  openSection,
  openSettings,
  test,
  writeTodo,
} from "./fixtures";

/**
 * Settings and the modal shell around it: every section opens with its footer on screen, the
 * modals share one header, one footer inset and one size, a dropdown opened inside a modal is on
 * top of it, and nothing scrolls sideways. Layout is measured from the boxes, not the stylesheet.
 */

const DESKTOP = { width: 1440, height: 900 };
const PHONE = { width: 390, height: 640 };
const APP = ["Profile", "Providers", "Agents", "Memory", "System"];
const PROJECT = ["Project", "Git", "Checks"];
/** Sections whose values are saved by the footer. */
const SAVING = ["Profile", "Agents", "Memory", "Project", "Git", "Checks"];

/** The close buttons that are on screen (a hidden one is out of the accessibility tree). */
const closeButtons = (modal: Locator) => modal.getByRole("button", { name: "Close" });

/** How far the last button of the footer sits from the bottom-right corner of its modal. */
async function footerInset(dialog: Locator) {
  return dialog.locator(".modal-acts").last().evaluate((node) => {
    const button = Array.from(node.querySelectorAll("button")).at(-1)!;
    const edge = (node.closest(".modal") as HTMLElement).getBoundingClientRect();
    const box = button.getBoundingClientRect();
    return { right: Math.round(edge.right - box.right), bottom: Math.round(edge.bottom - box.bottom) };
  });
}

/** The left edge of the title and of the first thing in the body of a modal. */
async function titleAndBodyLeft(dialog: Locator) {
  return dialog.evaluate((node) => {
    // Settings has two headers (the list and the open section): the body's own one lines up.
    const scope = (node.querySelector(".settings-main") as HTMLElement | null) ?? node;
    const title = scope.querySelector(".modal-header__title") as HTMLElement;
    const body = (scope.querySelector(".modal__body") ?? scope.querySelector(".modal-body")) as HTMLElement;
    const content = (body.querySelector("*") as HTMLElement | null) ?? body;
    return {
      title: Math.round(title.getBoundingClientRect().left),
      body: Math.round(content.getBoundingClientRect().left),
    };
  });
}

async function expectAligned(dialog: Locator, what: string) {
  const left = await titleAndBodyLeft(dialog);
  expect(Math.abs(left.title - left.body), `${what}: the title lines up with the body`).toBeLessThanOrEqual(1);
}

/** The footer of a modal is on screen, outside the scrolling body. */
async function expectFooterInside(settings: Locator, page: Page) {
  const foot = settings.locator(".settings-main > .modal-acts");
  await expect(foot).toBeVisible();
  // The height of the modal animates from one section to the next: poll the box, never sleep.
  await expect
    .poll(async () => {
      const box = (await foot.boundingBox())!;
      const modal = (await settings.boundingBox())!;
      return Math.round(box.y + box.height - (modal.y + modal.height));
    }, { message: "the footer does not stick out of the modal" })
    .toBeLessThanOrEqual(1);
  await expect
    .poll(async () => {
      const box = (await foot.boundingBox())!;
      return Math.round(box.y + box.height);
    }, { message: "the footer is on screen" })
    .toBeLessThanOrEqual(page.viewportSize()!.height + 1);
  const inBody = await settings.locator(".settings-body").evaluate((node) => node.querySelector(".modal-acts") !== null);
  expect(inBody, "the footer sits outside the scrolling body").toBe(false);
}

/** Each kind of modal sizes its own footer (Settings keeps one, an action modal another). */
async function expectFooterInset(dialog: Locator) {
  const inset = await footerInset(dialog);
  expect(inset.right, "the footer is inset").toBeGreaterThanOrEqual(12);
  expect(inset.bottom, "the footer is inset").toBeGreaterThanOrEqual(12);
}

/** The panel of a Select must be the topmost thing at its own centre (not behind the modal). */
async function expectOnTop(panel: Locator) {
  await expect(panel).toBeVisible();
  const topmost = await panel.evaluate((node) => {
    const box = node.getBoundingClientRect();
    const hit = document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2);
    return hit !== null && (hit === node || node.contains(hit));
  });
  expect(topmost, "the panel is above the modal that opened it").toBe(true);
}

test("desktop: every section is reachable, one close, each modal with its footer inset", async ({ page }) => {
  await page.setViewportSize(DESKTOP);
  await openHome(page, "alpha", () => writeTodo("alpha", "shell", "The modal shell is checked"));
  const settings = await openSettings(page);
  await expectNoOverflow(frame(page));
  await expectModalNoOverflow(settings);

  for (const name of [...APP, ...PROJECT]) {
    await openSection(settings, name);
    if (SAVING.includes(name)) {
      await expectFooterInside(settings, page);
    } else {
      await expect(settings.locator(".modal-acts")).toHaveCount(0);
    }
  }
  for (const gone of ["Presets", "Home", "New projects", "Models by kind", "Channels", "Memory sync"]) {
    await expect(settings.getByRole("button", { name: gone, exact: true })).toHaveCount(0);
  }

  // one close, top right, no back arrow; the title lines up with the body
  await openSection(settings, "Profile");
  await expect(closeButtons(settings)).toHaveCount(1);
  await expect(settings.getByRole("button", { name: "Back" })).toHaveCount(0);
  const modalBox = (await settings.boundingBox())!;
  const closeBox = (await closeButtons(settings).boundingBox())!;
  expect(closeBox.x + closeBox.width, "the close sits at the right edge").toBeGreaterThan(modalBox.x + modalBox.width - 40);
  expect(closeBox.y, "the close sits at the top").toBeLessThan(modalBox.y + 40);
  await expectAligned(settings, "Settings");
  await expectFooterInset(settings);

  // the other modals align, fit and keep their own footer inset (Settings has its own)
  await openSection(settings, "Providers");
  await settings.getByRole("button", { name: /^Edit / }).first().click();
  const edit = frame(page).getByRole("dialog", { name: /^Edit / });
  await expect(edit).toBeVisible();
  await expectFooterInset(edit);
  await expectAligned(edit, "Edit provider");
  await expectModalNoOverflow(edit);
  await edit.getByRole("button", { name: "Cancel" }).click();
  await expect(edit).toHaveCount(0);

  await settings.getByRole("button", { name: "Add provider" }).click();
  const wizard = frame(page).getByRole("dialog", { name: /Add connection/ });
  await expect(wizard).toBeVisible();
  await expectFooterInset(wizard);
  await expectAligned(wizard, "Add connection");
  await wizard.locator(".modal-header").first().getByRole("button", { name: "Close" }).click();
  await expect(wizard).toHaveCount(0);

  await closeButtons(settings).first().click();
  await frame(page).getByRole("button", { name: "All todos →" }).click();
  await frame(page).getByRole("button", { name: "Start session for shell" }).click();
  const start = frame(page).getByRole("dialog", { name: /Start/ });
  await expect(start).toBeVisible();
  await expectFooterInset(start);
  await expectAligned(start, "Start todo");
  await start.getByRole("button", { name: "Cancel" }).click();

  // the remove confirmation: a small dialog with the same header, the title over its text
  await page.goto("/");
  await page.locator(".pcard").first().getByRole("button", { name: "Project menu" }).click();
  await page.getByRole("menuitem", { name: /Remove from chassis/ }).click();
  const confirm = page.getByRole("alertdialog");
  await expect(confirm).toBeVisible();
  await expectModalNoOverflow(confirm);
  await expectAligned(confirm, "the confirm dialog");
  expect((await confirm.boundingBox())!.width, "a confirm dialog is narrow").toBeLessThanOrEqual(448);
  const header = confirm.locator(".modal-header");
  await expect(header.getByRole("button"), "the confirm dialog has no X").toHaveCount(0);
  await confirm.getByRole("button", { name: "Cancel" }).click();
  await expect(confirm).toHaveCount(0);

  // the add-project steps share the header
  await page.goto("/add");
  const add = page.getByRole("dialog", { name: "Add project" });
  await expectModalNoOverflow(add);
  const addHeader = add.locator(".modal-header");
  await expect(addHeader).toContainText("Step 1");
  // the close sits at the top of the header; the step progress makes the header taller than the
  // title row, so a pixel-centred button is not a rule of this modal
  const closeTop = (await add.getByRole("button", { name: "Close" }).boundingBox())!;
  const headerTop = (await addHeader.boundingBox())!;
  expect(closeTop.y).toBeGreaterThanOrEqual(headerTop.y - 1);
  expect(closeTop.y, "the close sits at the top of the header").toBeLessThan(headerTop.y + 40);
});

test("phone: the sections are a list and each opens with its footer on screen", async ({ page }) => {
  await page.setViewportSize(PHONE);
  await openHome(page);
  const settings = await openSettings(page);
  await expectNoOverflow(frame(page));
  await expectModalNoOverflow(settings);

  // the list: one close, no back
  await expect(closeButtons(settings)).toHaveCount(1);
  await expect(settings.getByRole("button", { name: "Back" })).toHaveCount(0);

  for (const name of [...APP, ...PROJECT]) {
    await openSection(settings, name);
    await expect(closeButtons(settings)).toHaveCount(1);
    if (SAVING.includes(name)) {
      await expectFooterInside(settings, page);
      const inset = await footerInset(settings);
      expect(inset.right).toBeGreaterThanOrEqual(12);
      expect(inset.bottom).toBeGreaterThanOrEqual(12);
    }
    await expectModalNoOverflow(settings);
    await settings.getByRole("button", { name: "Back" }).click();
    await expect(settings.getByRole("button", { name, exact: true })).toBeVisible();
  }

  // a wizard: the title and the body line up on a phone as well
  await openSection(settings, "Providers");
  await settings.getByRole("button", { name: "Add provider" }).click();
  const wizard = frame(page).getByRole("dialog", { name: /Add connection/ });
  await expect(wizard).toBeVisible();
  await expectAligned(wizard, "Add connection");
  await expectModalNoOverflow(wizard);
});

for (const [name, size] of [
  ["desktop", { width: 1280, height: 500 }],
  ["phone", { width: 390, height: 480 }],
] as const) {
  test(`${name}: in a short window the section list scrolls and Checks opens`, async ({ page }) => {
    await page.setViewportSize(size);
    await openHome(page);
    const dialog = await openSettings(page);

    const nav = dialog.locator(".settings-nav");
    const checks = nav.getByRole("button", { name: "Checks" });
    await expect.poll(() => nav.evaluate((node) => node.scrollHeight > node.clientHeight)).toBe(true);
    await checks.scrollIntoViewIfNeeded();
    await expect(checks).toBeInViewport();
    const navBox = (await nav.boundingBox())!;
    const itemBox = (await checks.boundingBox())!;
    expect(itemBox.y, "the item starts inside the list").toBeGreaterThanOrEqual(navBox.y - 1);
    expect(itemBox.y + itemBox.height, "the item ends inside the list").toBeLessThanOrEqual(navBox.y + navBox.height + 1);

    await checks.click();
    await expect(dialog.getByRole("button", { name: "Add command" })).toBeVisible();
    await expect(dialog.getByText("No checks defined.")).toBeVisible();
    // the body of the section is the scroller, not the whole modal
    const body = dialog.locator(".settings-body");
    expect(await body.evaluate((node) => getComputedStyle(node).overflowY)).toBe("auto");
    const modalBox = (await dialog.boundingBox())!;
    const bodyBox = (await body.boundingBox())!;
    expect(bodyBox.y + bodyBox.height).toBeLessThanOrEqual(modalBox.y + modalBox.height + 1);
  });
}

for (const size of [DESKTOP, PHONE]) {
  test(`the dropdowns of a modal open above it at ${size.width}x${size.height}`, async ({ page }) => {
    await page.setViewportSize(size);
    const shell = await openHome(page, "alpha", () =>
      writeTodo("alpha", "check-layering", "The dropdowns stay on top")
    );

    const settings = await openSettings(page);
    await openSection(settings, "Profile");
    await settings.getByRole("button", { name: "Language", exact: true }).click();
    const language = shell.getByRole("listbox", { name: "Language" });
    await expectOnTop(language);
    await language.getByRole("option").last().click();
    await expect(language).toHaveCount(0);
    await closeButtons(settings).first().click();
    await expect(settings).toHaveCount(0);

    await shell.getByRole("button", { name: "All todos →" }).click();
    if (size.width < 720) {
      // a phone shows one pane at a time: the Memory modal opens on its list of sections
      await shell.getByRole("navigation", { name: "Memory sections" }).getByRole("button", { name: "Todo" }).click();
    }
    await shell.getByRole("button", { name: "Start session for check-layering" }).click();
    const dialog = shell.getByRole("dialog", { name: /Start/ });
    await expect(dialog).toBeVisible();
    await dialog.getByRole("button", { name: "Model", exact: true }).click();
    const models = shell.getByRole("listbox", { name: "Model" });
    await expectOnTop(models);
    await models.getByRole("option").first().click();
    await dialog.getByRole("button", { name: "Cancel" }).click();
    await expect(dialog).toHaveCount(0);
  });
}

test("a saved project colour reaches the tab strip at once, and a saved theme and language survive F5", async ({ page }) => {
  await page.setViewportSize(DESKTOP);
  await openHome(page);
  const dot = page.locator(".tab", { hasText: "alpha" }).locator(".tab__dot");
  const before = await dot.evaluate((node) => (node as HTMLElement).style.background);

  const settings = await openSettings(page);
  await openSection(settings, "Project");
  await settings.getByLabel("Project badge color, hex").fill("#12ab34");
  await settings.locator(".settings-main > .modal-acts").getByRole("button", { name: "Save" }).click();
  await expect(settings.getByText("Saved")).toBeVisible();
  // the shell re-read GET /api/projects after the save: the dot follows with no reload
  await expect
    .poll(() => dot.evaluate((node) => (node as HTMLElement).style.background))
    .not.toBe(before);
  await expect
    .poll(() => dot.evaluate((node) => (node as HTMLElement).style.background))
    .toContain("18, 171, 52");

  // theme and language: chosen in Profile, applied on Save, still there after a reload
  await openSection(settings, "Profile");
  await settings.getByRole("button", { name: "Language", exact: true }).first().click();
  await frame(page).getByRole("listbox", { name: "Language" }).getByRole("option", { name: "Italiano", exact: true }).click();
  await settings.getByRole("radio", { name: "Light", exact: true }).click();
  await settings.getByRole("button", { name: "Save", exact: true }).click();
  await expect.poll(() => frame(page).locator("html").getAttribute("data-theme")).toBe("light");

  await page.reload();
  await expect(frame(page).getByRole("button", { name: "Impostazioni" })).toBeVisible();
  expect(await frame(page).locator("html").getAttribute("data-theme")).toBe("light");

  // put the English UI back for the specs that follow (the app setting is the server's)
  await frame(page).getByRole("button", { name: "Impostazioni" }).click();
  const again = frame(page).getByRole("dialog", { name: "Impostazioni" });
  await openSection(again, "Profilo");
  await again.getByRole("button", { name: "Lingua", exact: true }).first().click();
  await frame(page).getByRole("listbox", { name: "Lingua" }).getByRole("option", { name: "English", exact: true }).click();
  await again.getByRole("button", { name: "Salva", exact: true }).click();
  await expect(frame(page).getByRole("button", { name: "Settings" })).toBeVisible();
});
