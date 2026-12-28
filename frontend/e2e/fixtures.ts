import {
  test as base,
  expect,
  type FrameLocator,
  type Locator,
  type Page,
} from "@playwright/test";
import { execFileSync, spawn, type ChildProcess } from "node:child_process";
import {
  appendFileSync,
  cpSync,
  mkdirSync,
  readFileSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

/**
 * What every spec needs, kept in one place:
 *
 * - `server`: the chassis server started from `e2e/server.sh` (its own XDG dirs, port 8899, a UI
 *   build in `e2e/.tmp/dist`), which a test can stop and start again (item 3).
 * - `app`: a page already logged in (a one-time code, the same path the CLI uses).
 * - helpers for the synthetic projects and their runs, and the steps every spec repeats
 *   (the project frame, Settings, a todo, an event appended to a log).
 *
 * The locale is pinned twice: `locale: "en-US"` in `playwright.config.ts` for the browser, and
 * the `language: "en"` app setting `login` writes, which wins over the browser (the UI is it/en).
 */

const HERE = dirname(fileURLToPath(import.meta.url));
export const TMP = resolve(HERE, ".tmp");
const BACKEND = resolve(HERE, "../../backend");
const STATE_DIR = resolve(TMP, "state", "chassis");
const PORT = Number(process.env.CHASSIS_E2E_PORT ?? 8899);
// Node-side calls (health check) use the CLI's address; the browser uses chassis.localhost
// (`baseURL` in playwright.config.ts), where the login cookie is set.
export const BASE_URL = `http://127.0.0.1:${PORT}`;

export interface ProjectInfo {
  id: string;
  name: string;
  path: string;
  available: boolean;
}

/** The env `server.sh` gives the server, so a helper sees the same XDG dirs and key file. */
const TEST_ENV = {
  XDG_CONFIG_HOME: resolve(TMP, "config"),
  XDG_STATE_HOME: resolve(TMP, "state"),
  XDG_DATA_HOME: resolve(TMP, "data"),
  CHASSIS_TEST_ROOT: TMP,
  CHASSIS_KEYRING: "memory",
};

function python(args: string[]): string {
  return execFileSync("uv", ["run", "--project", BACKEND, "python", ...args], {
    encoding: "utf8",
    env: { ...process.env, ...TEST_ENV },
  }).trim();
}

/** Where the server reads (and the helpers write) the runs of a synthetic project. */
export function runsDir(project: string): string {
  return python([
    resolve(HERE, "run.py"),
    projectPath(project),
    "-",
    "--runs-dir",
  ]);
}

async function healthy(): Promise<boolean> {
  try {
    const response = await fetch(`${BASE_URL}/api/health`);
    return response.status === 401 || response.status === 200; // 401 = up, not logged in
  } catch {
    return false;
  }
}

async function waitFor(
  condition: () => Promise<boolean>,
  timeoutMs = 30_000
): Promise<void> {
  await expect
    .poll(condition, {
      timeout: timeoutMs,
      message: "e2e: timed out waiting for the server",
    })
    .toBe(true);
}

export class Server {
  private child: ChildProcess | null = null;

  async start(
    options: { reset?: boolean; build?: boolean } = {}
  ): Promise<void> {
    if (!options.reset && (await healthy())) {
      return;
    }
    if (options.reset) {
      // A server left behind by an aborted run would answer health and quietly keep the old
      // state; this suite is the only owner of its port, so it takes the port back.
      try {
        execFileSync("pkill", ["-f", `chassis serve --port ${PORT}`], {
          stdio: "ignore",
        });
      } catch {
        // nothing to kill
      }
      await waitFor(async () => !(await healthy()), 10_000).catch(
        () => undefined
      );
    }
    this.child = spawn("bash", [resolve(HERE, "server.sh")], {
      stdio: "inherit",
      env: {
        ...process.env,
        CHASSIS_E2E_PORT: String(PORT),
        E2E_KEEP: options.reset ? "0" : "1",
        E2E_SKIP_BUILD: options.build === false ? "1" : "0",
      },
    });
    await waitFor(healthy);
  }

  /** Stop and start again on the same state: the server restores the unfinished runs it finds. */
  async restart(): Promise<void> {
    await this.stop();
    await this.start({ build: false });
  }

  async stop(): Promise<void> {
    this.child?.kill("SIGTERM");
    this.child = null;
    await waitFor(async () => !(await healthy()), 15_000);
  }
}

/** The three synthetic projects, registered on the server (never the real registry). */
const projectsFile = resolve(TMP, "projects.json");

export function projectPaths(): string[] {
  return (
    JSON.parse(readFileSync(projectsFile, "utf8")) as { projects: string[] }
  ).projects;
}

export function projectPath(name: string): string {
  const found = projectPaths().find((path) => path.endsWith(`/${name}`));
  if (!found) {
    throw new Error(`e2e: no synthetic project ${name}`);
  }
  return found;
}

/** No run, no todo, no hand-written connection: each test starts from the same three projects. */
export function resetRuns(): void {
  for (const path of projectPaths()) {
    const name = path.split("/").at(-1) ?? "";
    rmSync(runsDir(name), { recursive: true, force: true });
    rmSync(resolve(path, ".chassis", "memory", "todo.md"), { force: true });
    for (const suffix of ["", "-wal", "-shm"]) {
      rmSync(resolve(runsDir(name), "..", `staging.sqlite${suffix}`), {
        force: true,
      });
    }
  }
  rmSync(connectionsFile(), { force: true });
}

/** The server's own connections file (never the real one: `e2e/.tmp/config/chassis/connections.toml`). */
export function connectionsFile(): string {
  return resolve(TMP, "config", "chassis", "connections.toml");
}

/** The server's registry of projects (`e2e/.tmp/config/chassis/projects.toml`). */
export function registryFile(): string {
  return resolve(TMP, "config", "chassis", "projects.toml");
}

/** The server's own settings file (`e2e/.tmp/config/chassis/config.toml`). */
export function appConfigFile(): string {
  return resolve(TMP, "config", "chassis", "config.toml");
}

/** One file of the user memory (`e2e/.tmp/config/chassis/memory/<name>`). */
export function userMemoryFile(name: string): string {
  return resolve(TMP, "config", "chassis", "memory", name);
}

/** The branches of a repository: a bare backup, or a project's memory (`.chassis`). */
export function branches(repo: string): string[] {
  return execFileSync(
    "git",
    ["-C", repo, "for-each-ref", "--format=%(refname:short)", "refs/heads"],
    { encoding: "utf8" }
  )
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
}

/** Write (or remove) a run of a synthetic project: the UI shows it as if an agent had made it. */
export function writeRun(
  project: string,
  runId: string,
  options: {
    status?: "running" | "idle" | "waiting_approval" | "done" | "error";
    awaiting?: boolean;
    task?: string;
    seq?: number;
    /** An open session (the UI's "live"): the one that can wait for the user. */
    live?: boolean;
    /** Add one more turn to the log: a new, unread turn end. */
    appendTurn?: boolean;
    /** `reasoning` (an orchestrator, the default) or `code` (a worker). */
    role?: "reasoning" | "code";
    /** The run id of the orchestrator a worker belongs to. */
    parent?: string;
    remove?: boolean;
  } = {}
): void {
  const args = [resolve(HERE, "run.py"), projectPath(project), runId];
  if (options.remove) {
    args.push("--remove");
  } else {
    args.push("--status", options.status ?? "running");
    if (options.awaiting) {
      args.push("--awaiting");
    }
    if (options.task) {
      args.push("--task", options.task);
    }
    if (options.seq !== undefined) {
      args.push("--seq", String(options.seq));
    }
    if (options.live) {
      args.push("--live");
    }
    if (options.appendTurn) {
      args.push("--append-turn");
    }
    if (options.role) {
      args.push("--role", options.role);
    }
    if (options.parent) {
      args.push("--parent", options.parent);
    }
  }
  python(args);
}

/**
 * Log in through a one-time code, as `chassis` does when it opens the browser, and register the
 * three synthetic projects (the same endpoint the add-project dialog uses; adding twice is a
 * no-op, so it does not matter that every spec logs in again).
 */
export async function login(page: Page): Promise<void> {
  const code = python([resolve(HERE, "code.py"), STATE_DIR]);
  await page.goto(`/?code=${encodeURIComponent(code)}`);
  await page.waitForURL((url) => !url.searchParams.has("code"));
  for (const path of projectPaths()) {
    // Right after a server start the project's memory repo may still be busy with its first
    // commit (git's index.lock), and the server answers 400; the next try finds it free.
    await expect
      .poll(
        async () =>
          (
            await page.request.post("/api/projects", {
              data: { path, trusted: true },
            })
          ).ok(),
        { timeout: 20_000 }
      )
      .toBe(true);
  }
  // Once, so the welcome panel does not sit in front of every screenshot. `onboarded` closes the
  // first-run wizard for good: the page that follows is the shell, not the wizard over it.
  await page.request.put("/api/app-settings", {
    data: { language: "en", user_name: "Ada", onboarded: true },
  });
  // A fresh load: the project list is read at mount (and every two minutes after that).
  await page.goto("/");
}

/**
 * The one-time-code login without touching the app settings: the first run (the onboarding spec)
 * needs the config as server.sh left it, no `[user] onboarded` written.
 */
export async function loginOnly(page: Page): Promise<void> {
  const code = python([resolve(HERE, "code.py"), STATE_DIR]);
  await page.goto(`/?code=${encodeURIComponent(code)}`);
  await page.waitForURL((url) => !url.searchParams.has("code"));
}

/** A fresh first run: the server restarts with its XDG dirs empty (no `[user] onboarded`). */
export async function resetServer(server: Server): Promise<void> {
  await server.start({ reset: true, build: false });
}

/** Register the synthetic project on the server, as the app's add does (idempotent). */
export async function registerProject(page: Page, name: string): Promise<void> {
  const response = await page.request.post("/api/projects", {
    data: { path: projectPath(name), trusted: true },
  });
  expect(response.ok()).toBeTruthy();
}

/**
 * Remove from the registry every project whose folder is under *folder*: a spec that adds
 * projects cleans up after itself, so the shared registry (and the Home it renders) is the same
 * for the specs that follow. The folders stay; this is only the registry.
 */
export async function removeProjectsUnder(
  page: Page,
  folder: string
): Promise<void> {
  const response = await page.request.get("/api/projects");
  if (!response.ok()) {
    return; // not logged in: nothing to clean
  }
  const list = (await response.json()) as ProjectInfo[];
  for (const project of list) {
    if (project.path.startsWith(folder)) {
      await page.request.delete(`/api/projects/${project.id}`);
    }
  }
}

/**
 * Nothing scrolls sideways: the page inside a frame, or the body of an open
 * modal, never needs a horizontal scroll. Every spec that renders a page or a modal asserts it.
 */
export async function expectNoOverflow(
  root: Page | FrameLocator,
  what = "the page"
): Promise<void> {
  const width = await root.locator("html").evaluate((node) => ({
    scroll: node.scrollWidth,
    client: node.clientWidth,
  }));
  expect(width.scroll, `${what} does not scroll sideways`).toBeLessThanOrEqual(
    width.client
  );
}

/** The same for a modal: the dialog itself and its scrolling body stay inside the screen. */
export async function expectModalNoOverflow(dialog: Locator): Promise<void> {
  const boxes = await dialog.evaluate((node) => {
    const body = node.querySelector(".modal__body") ?? node;
    const root = node.ownerDocument.documentElement;
    return {
      document: { scroll: root.scrollWidth, client: root.clientWidth },
      body: { scroll: body.scrollWidth, client: body.clientWidth },
    };
  });
  expect(
    boxes.document.scroll,
    "the page behind the modal stays put"
  ).toBeLessThanOrEqual(boxes.document.client);
  expect(
    boxes.body.scroll,
    "the modal body does not scroll sideways"
  ).toBeLessThanOrEqual(boxes.body.client);
}

/** The registered projects, with the ids the server assigned. */
export async function projects(page: Page): Promise<ProjectInfo[]> {
  const response = await page.request.get("/api/projects");
  expect(response.ok()).toBeTruthy();
  return (await response.json()) as ProjectInfo[];
}

export async function projectId(page: Page, name: string): Promise<string> {
  const list = await projects(page);
  const found = list.find((project) => project.name === name);
  if (!found) {
    throw new Error(`e2e: project ${name} is not registered`);
  }
  return found.id;
}

/** Open a project in the shell (`/p/<id>`) and wait for its frame. */
export async function openProject(page: Page, name: string): Promise<string> {
  const id = await projectId(page, name);
  await page.goto(`/p/${id}`);
  return id;
}

/** Open a run inside a project: the deep link the UI itself writes. */
export async function openRun(
  page: Page,
  project: string,
  runId: string
): Promise<void> {
  const id = await projectId(page, project);
  await page.goto(`/p/${id}/s/${runId}`);
  await expect(
    page.locator(".shell__frame:not([hidden])").first()
  ).toBeVisible();
}

/** The frame of the project in front: the workbench of one project is its own document. */
export function frame(page: Page): FrameLocator {
  return page.frameLocator(".shell__frame:not([hidden])").first();
}

/**
 * Log in, open a project and wait for its home (the new-session form); returns its frame.
 * `runs` writes the synthetic runs the test needs once the server is logged in and before the
 * project opens: the sidebar reads the list at mount, and a run written before the server's first
 * session call would be restored closed instead of live.
 */
export async function openHome(
  page: Page,
  name = "alpha",
  runs?: () => void | Promise<void>
): Promise<FrameLocator> {
  await login(page);
  await runs?.();
  await openProject(page, name);
  const shell = frame(page);
  await expect(
    shell.getByRole("region", { name: "New session" })
  ).toBeVisible();
  return shell;
}

/**
 * The diff modal, opened from the repo section of the session card (the docked card is
 * "Session details"; the modal is "Diff"): docked beside the chat when there is room, behind a
 * button in the chat header when there is not.
 */
export async function openDiff(shell: FrameLocator): Promise<Locator> {
  const docked = shell.getByRole("complementary", { name: "Session details" });
  const button = shell.getByRole("button", { name: "Session details" });
  await expect(docked.or(button)).toBeVisible();
  if ((await button.count()) > 0) {
    await button.click();
    await shell
      .getByRole("dialog", { name: "Session details" })
      .getByRole("button", { name: /^Changes vs main/ })
      .click();
  } else {
    await docked.getByRole("button", { name: /^Changes vs main/ }).click();
  }
  const diff = shell.getByRole("dialog", { name: "Diff" });
  await expect(diff).toBeVisible();
  return diff;
}

/** The sidebar of a project: always there on a desktop, behind Browse on a phone. */
export async function showSidebar(shell: FrameLocator): Promise<void> {
  const tabs = shell.getByRole("tablist", { name: "Workspace panels" });
  if (!(await tabs.isVisible())) {
    await shell.getByRole("button", { name: "Browse" }).click();
  }
  await expect(tabs).toBeVisible();
}

/** A connection written by hand: four models, a key from a fake variable (never a real key). */
export const GATEWAY = "E2E Gateway";
export const GATEWAY_COLOR = "#d49a68";
export const GATEWAY_CONNECTION = `[connections.gateway]
label = "${GATEWAY}"
harness = "claude-code"
enabled = true
models = ["gw-one", "gw-two", "gw-three", "gw-four"]
endpoint = "https://gw.example.test/anthropic"
color = "${GATEWAY_COLOR}"
[connections.gateway.secret]
command = "printenv E2E_GATEWAY_KEY"
`;

/** A connection written by hand in the e2e's own connections.toml (never the real one). */
export function writeConnections(toml: string): void {
  mkdirSync(dirname(connectionsFile()), { recursive: true });
  writeFileSync(connectionsFile(), toml, "utf-8");
}

/** Settings, opened from the sidebar footer. */
export async function openSettings(page: Page): Promise<Locator> {
  const shell = frame(page);
  await shell.getByRole("button", { name: "Settings" }).click();
  const settings = shell.getByRole("dialog", { name: "Settings" });
  await expect(settings).toBeVisible();
  return settings;
}

/** Open a Settings section by its name (on a phone the list is the first page). */
export async function openSection(
  settings: Locator,
  name: string
): Promise<void> {
  await settings.getByRole("button", { name, exact: true }).click();
  await expect(settings.getByRole("banner")).toContainText(name);
}

/** A todo in the project memory, so the Todo page and "Start session" have something to show. */
export function writeTodo(project: string, id: string, title: string): void {
  const dir = resolve(projectPath(project), ".chassis", "memory");
  mkdirSync(dir, { recursive: true });
  writeFileSync(
    resolve(dir, "todo.md"),
    [
      "---",
      "name: todo",
      "type: project",
      "description: Open work with priorities and the latest finished items",
      "updated: 2026-10-29",
      "---",
      "## Doing",
      "",
      "## Next",
      `- [P2] ${id} ${title} [stated]`,
      "",
      "## Done",
      "",
    ].join("\n")
  );
}

/** A note waiting in the memory queue of a project (the Memory badge counts it). */
export function queueNote(project: string, text: string): void {
  python([resolve(HERE, "note.py"), projectPath(project), text]);
}

/** Append raw lines to the log of a synthetic run: the thread shows them as events. */
export function appendLog(
  project: string,
  runId: string,
  ...lines: Array<Record<string, unknown>>
): void {
  appendFileSync(
    resolve(runsDir(project), `${runId}.jsonl`),
    lines.map((line) => JSON.stringify(line) + "\n").join("")
  );
}

/**
 * Replace the whole log of a synthetic run (a Claude-format transcript, one line per object).
 * Call it before `writeRun`: the server may read the run in between and keep the default log's
 * summary; `writeRun` keeps an existing log.
 */
export function replaceLog(
  project: string,
  runId: string,
  lines: Array<Record<string, unknown>>
): void {
  mkdirSync(runsDir(project), { recursive: true });
  writeFileSync(
    resolve(runsDir(project), `${runId}.jsonl`),
    lines.map((line) => JSON.stringify(line)).join("\n") + "\n"
  );
}

/** Turn a project folder into a git repo with one commit, then leave one change of each kind. */
export function gitRepo(project: string): void {
  const dir = projectPath(project);
  const git = (...args: string[]) =>
    execFileSync("git", ["-C", dir, ...args], {
      stdio: "ignore",
      env: {
        ...process.env,
        GIT_AUTHOR_NAME: "e2e",
        GIT_AUTHOR_EMAIL: "e2e@example.invalid",
        GIT_COMMITTER_NAME: "e2e",
        GIT_COMMITTER_EMAIL: "e2e@example.invalid",
      },
    });
  rmSync(resolve(dir, ".git"), { recursive: true, force: true });
  git("init", "-q", "-b", "main");
  git("config", "commit.gpgsign", "false");
  appendFileSync(resolve(dir, ".git", "info", "exclude"), ".chassis/\n");
  writeFileSync(resolve(dir, "tracked.txt"), "one\ntwo\n");
  git("add", "tracked.txt", "README.md");
  git("commit", "-q", "-m", "first");
  writeFileSync(resolve(dir, "tracked.txt"), "one\ntwo changed\n");
  writeFileSync(resolve(dir, "brand-new.txt"), "a new file\n");
}

/** Run git in a folder with the suite's own identity: never the developer's. */
function gitIn(folder: string, ...args: string[]): void {
  execFileSync("git", ["-c", "commit.gpgsign=false", "-C", folder, ...args], {
    stdio: "ignore",
    env: {
      ...process.env,
      GIT_AUTHOR_NAME: "e2e",
      GIT_AUTHOR_EMAIL: "e2e@example.invalid",
      GIT_COMMITTER_NAME: "e2e",
      GIT_COMMITTER_EMAIL: "e2e@example.invalid",
    },
  });
}

/** A git repo at *folder*: one commit and a README, or (`commit: false`) no commits yet. */
export function initRepo(
  folder: string,
  options: { commit?: boolean } = {}
): string {
  rmSync(folder, { recursive: true, force: true });
  mkdirSync(folder, { recursive: true });
  const name = folder.split("/").filter(Boolean).at(-1) ?? "project";
  writeFileSync(resolve(folder, "README.md"), `# ${name}\n`);
  gitIn(folder, "init", "-q", "-b", "main");
  if (options.commit !== false) {
    gitIn(folder, "add", "README.md");
    gitIn(folder, "commit", "-q", "-m", "first");
  }
  return folder;
}

/** A new project folder under e2e/.tmp/folders: a git repo with one commit. */
export function newFolder(name: string): string {
  return initRepo(resolve(TMP, "folders", name));
}

/** A copy of a registered project's folder, put next to it: it carries the same memory. */
export function copyOf(project: string, name: string): string {
  const target = resolve(TMP, "folders", name);
  rmSync(target, { recursive: true, force: true });
  cpSync(projectPath(project), target, { recursive: true });
  return target;
}

/** An empty bare repository under e2e/.tmp/backups: the local backup address of a test. */
export function bareBackup(name = "backup"): string {
  const folder = resolve(TMP, "backups", `${name}.git`);
  rmSync(folder, { recursive: true, force: true });
  mkdirSync(dirname(folder), { recursive: true });
  execFileSync("git", ["init", "-q", "--bare", folder], { stdio: "ignore" });
  return folder;
}

function profileText(name: string): string {
  return [
    "---",
    "name: profile",
    "type: user",
    "description: Who the user is",
    "updated: 2026-12-01",
    "---",
    "## Identity",
    "",
    `- Name: ${name} [stated]`,
    "",
    "## Environment",
    "",
    "## Tools and accounts",
    "",
    "## Expertise",
    "",
  ].join("\n");
}

function preferencesText(content: boolean): string {
  return [
    "---",
    "name: preferences",
    "type: user",
    "description: How the user works",
    "updated: 2026-12-01",
    "---",
    "## Communication",
    content ? "\n- Short sentences, please. [stated]" : "",
    "",
    "## Work style",
    "",
    "## Safety",
    "",
  ].join("\n");
}

/** A `user` branch in *bare*, holding a user memory the onboarding can restore. */
export function userMemoryBranch(
  bare: string,
  options: { name?: string; content?: boolean } = {}
): void {
  const work = resolve(TMP, "work", `user-memory-${process.pid}-${Date.now()}`);
  mkdirSync(work, { recursive: true });
  gitIn(work, "init", "-q", "-b", "main");
  writeFileSync(
    resolve(work, "profile.md"),
    profileText(options.name ?? "Grace")
  );
  writeFileSync(
    resolve(work, "preferences.md"),
    preferencesText(Boolean(options.content))
  );
  gitIn(work, "add", "profile.md", "preferences.md");
  gitIn(work, "commit", "-q", "-m", "user memory");
  gitIn(work, "push", "-q", bare, "HEAD:refs/heads/user");
  rmSync(work, { recursive: true, force: true });
}

/** A `project/<id>` branch in *bare*: a project memory the app can import. */
export function projectMemoryBranch(
  bare: string,
  options: { id: string; name: string; vision?: string }
): void {
  const work = resolve(
    TMP,
    "work",
    `project-memory-${options.id}-${Date.now()}`
  );
  mkdirSync(resolve(work, "memory"), { recursive: true });
  writeFileSync(
    resolve(work, "chassis.toml"),
    `name = "${options.name}"\n\n[project]\nid = "${options.id}"\n`
  );
  writeFileSync(
    resolve(work, "memory", "MEMORY.md"),
    `# Memory\n\n- the ${options.name} project, imported [stated]\n`
  );
  writeFileSync(
    resolve(work, "memory", "project.md"),
    [
      "---",
      "name: project",
      "type: project",
      "description: What this project is and what it is for",
      "updated: 2026-12-01",
      "---",
      "## Purpose",
      "",
      `- ${options.vision ?? `the vision of ${options.name}`} [stated]`,
      "",
    ].join("\n")
  );
  gitIn(work, "init", "-q", "-b", "main");
  gitIn(work, "add", "-A");
  gitIn(work, "commit", "-q", "-m", "project memory");
  gitIn(work, "push", "-q", bare, `HEAD:refs/heads/project/${options.id}`);
  rmSync(work, { recursive: true, force: true });
}

/** One fact in a project's memory, committed: a memory the app treats as one with content. */
export function seedProjectMemory(folder: string): void {
  const meta = resolve(folder, ".chassis");
  const file = resolve(meta, "memory", "project.md");
  const text = readFileSync(file, "utf-8").replace(
    "## Purpose",
    "## Purpose\n\n- It has a purpose [stated]"
  );
  writeFileSync(file, text);
  gitIn(meta, "add", "-A");
  gitIn(meta, "commit", "-q", "-m", "memory: a fact");
}

/** One `.bundle` file with every branch of *bare*: the "backup file" restore path. */
export function bundleOf(bare: string, name = "chassis-memory.bundle"): string {
  const file = resolve(TMP, "backups", name);
  mkdirSync(dirname(file), { recursive: true });
  rmSync(file, { force: true });
  gitIn(bare, "bundle", "create", file, "--all");
  return file;
}

export interface Box {
  x: number;
  y: number;
  width: number;
  height: number;
}

/**
 * A floating menu must sit against the box that opened it, not float somewhere in the viewport:
 * above or below its trigger, a few pixels away, and horizontally overlapping it.
 */
export function expectAdjacent(trigger: Box, menu: Box): void {
  const below = menu.y >= trigger.y + trigger.height - 1;
  const above = menu.y + menu.height <= trigger.y + 1;
  expect(below || above, "the menu is above or below its trigger").toBe(true);
  const distance = below
    ? menu.y - (trigger.y + trigger.height)
    : trigger.y - (menu.y + menu.height);
  expect(distance, "the menu touches its trigger").toBeGreaterThanOrEqual(-1);
  expect(
    distance,
    "the menu is adjacent to its trigger, not across the screen"
  ).toBeLessThanOrEqual(8);
  expect(
    menu.x < trigger.x + trigger.width && menu.x + menu.width > trigger.x,
    "the menu lines up with its trigger horizontally"
  ).toBe(true);
}

export const test = base.extend<{ reset: void }, { server: Server }>({
  // Every test starts from empty projects: the state dir is shared by the whole run.
  reset: [
    async ({ server }, use) => {
      expect(server).toBeTruthy();
      resetRuns();
      await use();
    },
    { auto: true },
  ],
  server: [
    async ({}, use) => {
      const server = new Server();
      await server.start({ reset: true });
      await use(server);
      await server.stop().catch(() => undefined);
    },
    { scope: "worker" },
  ],
  page: async ({ page, server }, use) => {
    // Every page the tests see belongs to the e2e server only.
    expect(server).toBeTruthy();
    await use(page);
  },
});

export { expect };
