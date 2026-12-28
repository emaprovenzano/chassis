import { createServer, type Server } from "node:http";
import type { Locator } from "@playwright/test";
import {
  expect,
  expectModalNoOverflow,
  expectNoOverflow,
  frame,
  GATEWAY,
  GATEWAY_CONNECTION,
  openHome,
  openSection,
  openSettings,
  projectId,
  test,
  writeConnections,
} from "./fixtures";

/**
 * Connections against the real server: the provider list and the edit modal write the registry
 * and every dropdown follows, and the add-connection wizard talks to two small local stubs (a
 * model list at the origin, a 404). The connection edited is one this file writes (E2E Gateway,
 * four models, the key from a fake variable): the models of Claude Pro come from the agent
 * installed on the machine, which a test must not depend on. Nothing here uses a real key.
 */

const DESKTOP = { width: 1440, height: 900 };
const PHONE = { width: 390, height: 640 };
const API_KEY_CHOICE = /Claude Code — with an API key on another server/;

/** One connection of the Providers list: the rows are list items (no table). */
const row = (settings: Locator, label: string) =>
  settings.getByRole("listitem").filter({ hasText: label }).first();

/** A stub endpoint. `none`: 404 everywhere. `origin`: a model list at `/v1/models` (DeepSeek's shape). */
async function stubEndpoint(mode: "none" | "origin"): Promise<{ server: Server; baseUrl: string }> {
  const server = createServer((request, response) => {
    if (request.method === "GET" && mode === "origin" && request.url === "/v1/models") {
      response.writeHead(200, { "content-type": "application/json" });
      response.end(JSON.stringify({ data: [{ id: "deepseek-v4.1-flash" }, { id: "deepseek-v4-pro" }] }));
      return;
    }
    response.writeHead(404, { "content-type": "application/json" });
    response.end(JSON.stringify({ error: { message: "not found" } }));
  });
  await new Promise<void>((done) => server.listen(0, "127.0.0.1", done));
  const address = server.address();
  const port = typeof address === "object" && address !== null ? address.port : 0;
  return { server, baseUrl: `http://127.0.0.1:${port}` };
}

async function openWizard(page: import("@playwright/test").Page) {
  const settings = await openSettings(page);
  await openSection(settings, "Providers");
  await settings.getByRole("button", { name: "Add provider" }).click();
  const wizard = frame(page).getByRole("dialog", { name: /Add connection/ });
  await expect(wizard).toBeVisible();
  return wizard;
}

test("desktop: the provider list, the edit modal writes colour and models, the list and the home form follow", async ({ page }) => {
  writeConnections(GATEWAY_CONNECTION);
  await page.setViewportSize(DESKTOP);
  const shell = await openHome(page);
  const settings = await openSettings(page);
  await openSection(settings, "Providers");

  // one row per connection: harness, source of the key, state and the models
  await expect(row(settings, GATEWAY)).toContainText("Claude Code");
  await expect(row(settings, GATEWAY)).toContainText("API key");
  await expect(row(settings, GATEWAY)).toContainText("4 models");
  await expectNoOverflow(shell);
  await expectModalNoOverflow(settings);

  await settings.getByRole("button", { name: `Edit ${GATEWAY}` }).click();
  const dialog = shell.getByRole("dialog", { name: `Edit ${GATEWAY}` });
  await expect(dialog).toBeVisible();
  const hex = dialog.getByLabel("Badge color, hex");
  const picker = dialog.getByLabel("Badge color", { exact: true });
  const hexBox = (await hex.boundingBox())!;
  const pickerBox = (await picker.boundingBox())!;
  expect(Math.abs(hexBox.y + hexBox.height / 2 - (pickerBox.y + pickerBox.height / 2)), "colour and hex on one row").toBeLessThan(8);
  await expect(dialog.getByRole("checkbox")).toHaveCount(4);
  await expect(dialog.getByRole("checkbox", { name: "gw-one", exact: true })).toBeChecked();
  const save = dialog.getByRole("button", { name: "Save" });
  await expect(save).toBeDisabled();

  // a colour and two models less: Save wakes up
  await hex.fill("#123456");
  await dialog.getByRole("checkbox", { name: "gw-three", exact: true }).uncheck();
  await dialog.getByRole("checkbox", { name: "gw-four", exact: true }).uncheck();
  await expect(save).toBeEnabled();
  await save.click();
  await expect(dialog).toHaveCount(0);

  // the list follows without a reload: two models
  await expect(row(settings, GATEWAY)).toContainText("2 models");
  // The colour is stored with the connection; the row shows no badge of its own, so the
  // proof the shell re-read it is the settings the tab holds (GET /api/p/<id>/settings).
  const id = await projectId(page, "alpha");
  const stored = (await (
    await page.request.get(`/api/p/${id}/settings`)
  ).json()) as { appearance?: { connection_colors?: Record<string, string> } };
  expect(stored.appearance?.connection_colors?.gateway).toBe("#123456");

  // and so does the home form: pick the connection, only the checked models are offered
  await settings.getByRole("button", { name: "Close" }).first().click();
  const form = shell.getByRole("region", { name: "New session" });
  await form.getByRole("button", { name: "Connection", exact: true }).click();
  await shell.getByRole("listbox", { name: "Connection" }).getByRole("option", { name: GATEWAY }).click();
  await form.getByRole("button", { name: "Model", exact: true }).click();
  const panel = shell.getByRole("listbox", { name: "Model" });
  await expect(panel).toBeVisible();
  expect((await panel.getByRole("option").allInnerTexts()).map((text) => text.trim().toLowerCase())).toEqual(["gw-one", "gw-two"]);
});

test("phone: the provider list becomes one card per connection and the edit modal fits", async ({ page }) => {
  writeConnections(GATEWAY_CONNECTION);
  await page.setViewportSize(PHONE);
  const shell = await openHome(page);
  const settings = await openSettings(page);
  await openSection(settings, "Providers");

  await expectNoOverflow(shell);
  await expectModalNoOverflow(settings);
  await expect(row(settings, GATEWAY)).toContainText("Claude Code");
  await expect(row(settings, GATEWAY)).toContainText("4 models");

  await settings.getByRole("button", { name: `Edit ${GATEWAY}` }).click();
  const dialog = shell.getByRole("dialog", { name: `Edit ${GATEWAY}` });
  await expect(dialog).toBeVisible();
  await expectNoOverflow(shell);
  await expectModalNoOverflow(dialog);
  // the model list scrolls inside the modal body instead of growing the page
  const last = dialog.getByRole("checkbox", { name: "gw-four", exact: true });
  await last.scrollIntoViewIfNeeded();
  await expect(last).toBeVisible();
});

/** Open the API-key wizard on "Other (custom address)": name, address, and a key or a variable. */
async function fillCustom(page: import("@playwright/test").Page, wizard: Locator, name: string, url: string) {
  await frame(page).getByRole("button", { name: API_KEY_CHOICE }).click();
  await wizard.getByRole("textbox", { name: "Name this configuration" }).fill(name);
  await wizard.getByRole("button", { name: "Choose the provider of the API" }).click();
  await frame(page).getByRole("listbox", { name: "Choose the provider of the API" }).getByRole("option", { name: "Other (custom address)" }).click();
  await wizard.getByRole("textbox", { name: "Server URL" }).fill(url);
}

test("the API-key wizard reads the model list at the origin and does not call a 404 a connection", async ({ page }) => {
  const stub = await stubEndpoint("origin");
  try {
    await page.setViewportSize(DESKTOP);
    await openHome(page);
    const wizard = await openWizard(page);
    await fillCustom(page, wizard, "DeepSeek", `${stub.baseUrl}/anthropic`);
    await expect(wizard.getByText(/usually it ends with \/anthropic/)).toBeVisible();
    await wizard.getByRole("textbox", { name: "API key" }).fill("e2e-not-a-real-key");

    // no model yet: the connection test is not offered
    await expect(wizard.getByRole("button", { name: "Test the connection" })).toBeDisabled();
    // the list lives at the origin, not under /anthropic
    await wizard.getByRole("button", { name: "Read the models" }).click();
    const flash = wizard.getByRole("checkbox", { name: "deepseek-v4.1-flash" });
    await expect(flash).toBeVisible({ timeout: 20_000 });
    await flash.check();
    await expect(wizard.getByRole("button", { name: "Test the connection" })).toBeEnabled();

    // POST /v1/messages answers 404: an address, not a connection
    await wizard.getByRole("button", { name: "Test the connection" }).click();
    await expect(wizard.getByText("Wrong address: the server answered 404 / not found.")).toBeVisible({ timeout: 20_000 });
    await expectModalNoOverflow(wizard);
  } finally {
    await new Promise<void>((done) => stub.server.close(() => done()));
  }
});

test("the wizard takes the key from a variable, falls back to typed models when the server lists none", async ({ page }) => {
  const stub = await stubEndpoint("none");
  try {
    await page.setViewportSize(PHONE);
    await openHome(page);
    const wizard = await openWizard(page);
    await fillCustom(page, wizard, "Gateway", stub.baseUrl);

    // chassis does not read the key: it names a variable of the server's environment
    await wizard.getByRole("button", { name: "Or use an environment variable" }).click();
    await wizard.getByRole("textbox", { name: "Variable name" }).fill("E2E_GATEWAY_KEY");
    await wizard.getByRole("button", { name: "Read the models" }).click();
    await expect(wizard.getByText(/This server does not list its models/)).toBeVisible({ timeout: 20_000 });
    await wizard.getByLabel("Models, one per line").fill("gateway-model-a\ngateway-model-b");
    await expect(wizard.getByRole("checkbox", { name: "gateway-model-a" })).toBeChecked();
    await expect(wizard.getByRole("button", { name: "Save" })).toBeEnabled();
    await expectModalNoOverflow(wizard);
  } finally {
    await new Promise<void>((done) => stub.server.close(() => done()));
  }
});

test("the key section of an edit modal names the source, never a value", async ({ page }) => {
  const command = "printenv E2E_GATEWAY_KEY";
  writeConnections(`[connections.cmd]
label = "Command connection"
harness = "claude-code"
enabled = true
models = ["m"]
endpoint = "https://cmd.example.test/anthropic"
[connections.cmd.secret]
command = "${command}"
`);
  await page.setViewportSize(PHONE);
  const shell = await openHome(page);
  const settings = await openSettings(page);
  await openSection(settings, "Providers");

  await settings.getByRole("button", { name: "Edit Command connection" }).click();
  const cmd = shell.getByRole("dialog", { name: /Edit Command connection/ });
  await expect(cmd.getByText(command)).toBeVisible();
  // the server resolved the command: the dot says the key is there
  await expect(cmd.getByText("Key present")).toBeVisible({ timeout: 20_000 });
  await expectModalNoOverflow(cmd);
});
