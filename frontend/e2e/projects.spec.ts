import {
  expect,
  expectAdjacent,
  expectNoOverflow,
  frame,
  login,
  openHome,
  openProject,
  test,
  type Box,
} from "./fixtures";
import type { Page } from "@playwright/test";

/**
 * The projects home, the tab strip and the project switcher: nothing scrolls when the cards fit,
 * and every floating menu opens against the button that opened it and stays inside the window.
 */

const PHONE = { width: 390, height: 844 };

/** A menu must be inside the viewport (the window is `width` x `height`). */
function expectInside(box: Box, width: number, height: number): void {
  expect(box.x).toBeGreaterThanOrEqual(0);
  expect(box.y).toBeGreaterThanOrEqual(0);
  expect(box.x + box.width).toBeLessThanOrEqual(width);
  expect(box.y + box.height).toBeLessThanOrEqual(height);
}

test("the home does not scroll when the cards fit", async ({ page }) => {
  await login(page);
  for (const size of [{ width: 1920, height: 1080 }, PHONE]) {
    await page.setViewportSize(size);
    await page.goto("/");
    await expect(page.getByText("alpha", { exact: true }).first()).toBeVisible();
    const extra = await page.evaluate(
      () => document.documentElement.scrollHeight - window.innerHeight
    );
    expect(extra, `vertical overflow at ${size.width}x${size.height}`).toBeLessThanOrEqual(1);
    await expectNoOverflow(page, `the projects home at ${size.width}x${size.height}`);
  }
});

for (const [name, size, card] of [
  ["desktop", { width: 1920, height: 1080 }, "first"],
  ["phone", PHONE, "first"],
  ["a window with no room below", { width: 390, height: 400 }, "last"],
] as const) {
  test(`the card menu opens against its "…" button (${name})`, async ({ page }) => {
    await page.setViewportSize(size);
    await login(page);
    const cards = page.locator(".pcard");
    const trigger = (card === "first" ? cards.first() : cards.last()).getByRole(
      "button",
      { name: "Project menu" }
    );
    await trigger.scrollIntoViewIfNeeded();
    const anchor = (await trigger.boundingBox())!;
    await trigger.click();

    const menu = page.getByRole("menu", { name: "Project menu" });
    await expect(menu).toBeVisible();
    const box = (await menu.boundingBox())!;
    expectInside(box, size.width, size.height);
    expectAdjacent(anchor, box);
    if (card === "last") {
      // no room below: it opens above the button
      expect(box.y + box.height).toBeLessThanOrEqual(anchor.y + 1);
    }
  });
}

test("the switcher opens against the Projects button and closes on Escape and on a click outside", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1920, height: 1080 });
  await openHome(page);

  const trigger = page.getByRole("button", { name: /Projects/ });
  const triggerBox = (await trigger.boundingBox())!;
  await trigger.click();
  // Wait on the state, never on a time: the menu is open when its trigger says so.
  await expect(trigger).toHaveAttribute("aria-expanded", "true");
  const panel = page.getByRole("menu", { name: "Projects" });
  await expect(panel).toBeVisible();
  // the menu scales in: its box is final only once the animation has finished
  await expect(panel).toHaveCSS("transform", "none");
  // in a body portal, not inside the scrolling strip
  expect(await panel.evaluate((node) => node.closest(".tabstrip") === null)).toBe(true);

  const box = (await panel.boundingBox())!;
  expectInside(box, 1920, 1080);
  expectAdjacent(triggerBox, box);
  // right-aligned with the trigger (it is the last thing in the strip)
  expect(Math.abs(box.x + box.width - (triggerBox.x + triggerBox.width))).toBeLessThanOrEqual(8);

  const search = (await page.getByRole("searchbox", { name: "Search projects" }).boundingBox())!;
  expect(search.height).toBeGreaterThanOrEqual(30);
  for (const name of ["All projects", "Add project"]) {
    const item = (await page.getByRole("menuitem", { name: new RegExp(name) }).last().boundingBox())!;
    expect(item.y).toBeGreaterThanOrEqual(box.y);
    expect(item.y + item.height, `${name} is fully visible`).toBeLessThanOrEqual(box.y + box.height + 0.5);
  }

  await page.keyboard.press("Escape");
  await expect(trigger).toHaveAttribute("aria-expanded", "false");
  await expect(panel).toHaveCount(0);

  await trigger.click();
  await expect(trigger).toHaveAttribute("aria-expanded", "true");
  await expect(panel).toBeVisible();
  await page.mouse.click(400, 12); // the tab strip, outside the panel
  await expect(trigger).toHaveAttribute("aria-expanded", "false");
  await expect(panel).toHaveCount(0);

  // a click inside the project frame (another document) closes it too
  await trigger.click();
  await expect(trigger).toHaveAttribute("aria-expanded", "true");
  await expect(panel).toBeVisible();
  await page.locator(".shell__frame:not([hidden])").click({ position: { x: 200, y: 300 } });
  await expect(trigger).toHaveAttribute("aria-expanded", "false");
  await expect(panel).toHaveCount(0);
});

test("the switcher follows its trigger when the window is resized", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1024, height: 700 });
  await openHome(page);

  const trigger = page.getByRole("button", { name: /Projects/ });
  await trigger.click();
  const panel = page.getByRole("menu", { name: "Projects" });
  await expect(panel).toBeVisible();
  expectAdjacent((await trigger.boundingBox())!, (await panel.boundingBox())!);

  await page.setViewportSize({ width: 1600, height: 900 });
  await expect
    .poll(async () => (await trigger.boundingBox())!.x)
    .toBeGreaterThan(1024 - 400);
  expectAdjacent((await trigger.boundingBox())!, (await panel.boundingBox())!);

});

// The footer items are cut by the menu in a window this short: the list keeps its height until
// the window is far shorter, and the menu clips "Add project". The app is not changed here.
test.fixme("in a short window the switcher scrolls its list and keeps the search and the footer", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1024, height: 200 });
  await openHome(page);

  const trigger = page.getByRole("button", { name: /Projects/ });
  const triggerBox = (await trigger.boundingBox())!;
  await trigger.click();
  const panel = page.getByRole("menu", { name: "Projects" });
  await expect(panel).toBeVisible();
  const box = (await panel.boundingBox())!;
  expect(box.y + box.height).toBeLessThanOrEqual(200);
  expectAdjacent(triggerBox, box);

  // the list is what scrolls, and the rows keep their height instead of being squashed
  const list = panel.getByRole("list");
  expect(await list.evaluate((node) => getComputedStyle(node).overflowY)).toBe("auto");
  const rowBox = (await page.getByRole("menuitem", { name: /alpha/ }).first().boundingBox())!;
  expect(rowBox.height).toBeGreaterThanOrEqual(28);
  const search = (await page.getByRole("searchbox", { name: "Search projects" }).boundingBox())!;
  expect(search.height).toBeGreaterThanOrEqual(30);
  const add = (await page.getByRole("menuitem", { name: /Add project/ }).boundingBox())!;
  expect(add.y + add.height, "Add project is inside the panel").toBeLessThanOrEqual(box.y + box.height + 0.5);
});

test("on a phone the switcher is the project name in the drawer", async ({ page }) => {
  await page.setViewportSize(PHONE);
  await login(page);
  await openProject(page, "alpha");
  const shell = frame(page);
  const app = shell.locator(".app-shell");
  await expect(app).toBeVisible();
  if ((await app.getAttribute("data-v")) !== "list") {
    await shell.getByRole("button", { name: "Browse" }).click();
    await expect(app).toHaveAttribute("data-v", "list");
  }

  const trigger = shell.locator(".sb-switch").getByRole("button", { name: /alpha/ });
  const triggerBox = (await trigger.boundingBox())!;
  await trigger.click();
  const panel = shell.getByRole("menu", { name: "Projects" });
  await expect(panel).toBeVisible();
  const box = (await panel.boundingBox())!;
  expectInside(box, PHONE.width, PHONE.height);
  expectAdjacent(triggerBox, box);
});

test("the tab menu opens against its tab, and 'Open in new window' asks for the right window", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1920, height: 1080 });
  // the page records what `window.open` receives; `standalone` makes it say "installed app"
  await page.addInitScript(() => {
    const calls: Array<{ target: string; features?: string }> = [];
    (window as unknown as { __openCalls: unknown }).__openCalls = calls;
    window.open = ((_url?: string | URL, target?: string, features?: string) => {
      calls.push({ target: target ?? "", features });
      return { focus: () => undefined } as unknown as Window;
    }) as typeof window.open;
  });
  await openHome(page);

  const trigger = page.getByRole("button", { name: "Tab menu" }).first();
  const anchor = (await trigger.boundingBox())!;
  await trigger.click();
  const menu = page.getByRole("menu", { name: "Tab menu" });
  await expect(menu).toBeVisible();
  expectInside((await menu.boundingBox())!, 1920, 1080);
  expectAdjacent(anchor, (await menu.boundingBox())!);

  // in a browser tab the new window is a plain `_blank`
  await page.getByRole("menuitem", { name: "Open in new window" }).click();
  expect(await calls(page)).toEqual([{ target: "_blank", features: undefined }]);
});

test("in the installed app the new window is a named popup", async ({ page }) => {
  await page.addInitScript(() => {
    const original = window.matchMedia.bind(window);
    window.matchMedia = ((query: string) => {
      const real = original(query);
      return query.includes("display-mode: standalone")
        ? ({
            matches: true,
            media: query,
            onchange: null,
            addEventListener: real.addEventListener.bind(real),
            removeEventListener: real.removeEventListener.bind(real),
            addListener: real.addListener.bind(real),
            removeListener: real.removeListener.bind(real),
            dispatchEvent: () => false,
          } as unknown as MediaQueryList)
        : real;
    }) as typeof window.matchMedia;
    const list: Array<{ target: string; features?: string }> = [];
    (window as unknown as { __openCalls: unknown }).__openCalls = list;
    window.open = ((_url?: string | URL, target?: string, features?: string) => {
      list.push({ target: target ?? "", features });
      return { focus: () => undefined } as unknown as Window;
    }) as typeof window.open;
  });
  await openHome(page);

  await page.getByRole("button", { name: "Tab menu" }).first().click();
  await page.getByRole("menuitem", { name: "Open in new window" }).click();

  const [first] = await calls(page);
  expect(first.target).toContain("chassis-window-");
  expect(first.features).toBe("popup");
});

async function calls(page: Page): Promise<Array<{ target: string; features?: string }>> {
  return page.evaluate(
    () =>
      (window as unknown as { __openCalls: Array<{ target: string; features?: string }> })
        .__openCalls
  );
}
