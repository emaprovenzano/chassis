import { expect, expectNoOverflow, openHome, test } from "./fixtures";

/**
 * The new-session form as laid out in a real browser: the kind tab above the box, only attach and
 * send inside it, the dropdowns under it on one row, and a Select whose panel stays on screen.
 * Starting a session needs an agent, so what the form does with its values is a vitest matter.
 */

test("the kind tab is above the box, attach and send are inside it, the dropdowns sit under it", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1920, height: 1080 });
  const shell = await openHome(page);
  const form = shell.getByRole("region", { name: "New session" });
  await expectNoOverflow(shell);

  const kind = form.getByRole("tablist", { name: "Session type" });
  await expect(kind.getByRole("tab", { name: "Lead" })).toHaveAttribute(
    "aria-selected",
    "true"
  );
  const box = form.getByRole("textbox", { name: "Message" });
  const kindBox = (await kind.boundingBox())!;
  const boxBox = (await box.boundingBox())!;
  expect(kindBox.y + kindBox.height).toBeLessThanOrEqual(boxBox.y + 1);

  // attach on the left, send on the right, both inside the box's frame
  const attach = (await form
    .getByRole("button", { name: "Attach files — coming soon" })
    .boundingBox())!;
  const send = (await form
    .getByRole("button", { name: "Start session" })
    .boundingBox())!;
  expect(attach.x).toBeLessThan(send.x);
  expect(attach.y).toBeGreaterThanOrEqual(boxBox.y);
  expect(send.y).toBeGreaterThanOrEqual(boxBox.y);

  // the dropdowns sit under the box, on one row, as controls and not as labels
  const rows = [];
  for (const name of ["Effort", "Connection", "Model"]) {
    const dropdown = form.getByRole("button", { name, exact: true });
    await expect(dropdown).toBeVisible();
    const rect = (await dropdown.boundingBox())!;
    expect(rect.height).toBeGreaterThanOrEqual(24);
    rows.push(rect);
  }
  for (const rect of rows) {
    expect(rect.y).toBeGreaterThan(boxBox.y + boxBox.height - 40);
  }
  expect(new Set(rows.map((rect) => Math.round(rect.y))).size).toBe(1);

  // the Effort panel lists the levels and closes on Escape
  await form.getByRole("button", { name: "Effort", exact: true }).click();
  const effort = shell.getByRole("listbox", { name: "Effort" });
  await expect(effort).toBeVisible();
  await expect(effort.getByRole("option", { name: "Medium" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(effort).toHaveCount(0);
});

for (const size of [
  { width: 1440, height: 900 },
  { width: 390, height: 844 },
]) {
  test(`a Select: the caret at the far end and a panel inside the window at ${size.width}px`, async ({
    page,
  }) => {
    await page.setViewportSize(size);
    const shell = await openHome(page);
    const model = shell
      .getByRole("region", { name: "New session" })
      .getByRole("button", { name: "Model", exact: true });
    await expect(model).toBeEnabled();

    const parts = await model.evaluate((node) => {
      const outer = node.getBoundingClientRect();
      return {
        right: outer.right,
        caretRight: node
          .querySelector(".select__caret")!
          .getBoundingClientRect().right,
      };
    });
    expect(parts.caretRight, "the caret sits at the right end").toBeGreaterThan(
      parts.right - 24
    );

    await model.click();
    const panel = shell.getByRole("listbox", { name: "Model" });
    await expect(panel).toBeVisible();
    const rect = (await panel.boundingBox())!;
    expect(rect.x).toBeGreaterThanOrEqual(0);
    expect(rect.x + rect.width).toBeLessThanOrEqual(size.width);
    expect(rect.y + rect.height).toBeLessThanOrEqual(size.height);
    await expectNoOverflow(shell);
    await panel.getByRole("option").first().click();
    await expect(panel).toHaveCount(0);
  });
}
