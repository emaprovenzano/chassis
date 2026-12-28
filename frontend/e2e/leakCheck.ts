import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import {
  existsSync,
  mkdirSync,
  readdirSync,
  readFileSync,
  statSync,
  writeFileSync,
} from "node:fs";
import { homedir } from "node:os";
import { delimiter, dirname, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";

/**
 * The isolation check around a whole run: the e2e never writes outside `e2e/.tmp`.
 *
 * The `opencode.json` leak this guards against came from a `chassis init` started with the e2e
 * environment on a real folder: the guard in the backend now refuses it, and this check proves
 * the run did not do it another way. `globalSetup` refuses an environment that points outside
 * the e2e folders, then takes a snapshot; `globalTeardown` compares and fails the run.
 */

const HERE = dirname(fileURLToPath(import.meta.url));
export const TMP = resolve(HERE, ".tmp");
const REPO = resolve(HERE, "../..");
const SNAPSHOT = resolve(TMP, "leak-before.json");

/** What `e2e/server.sh` sets for the server: each one must land inside `e2e/.tmp`. */
const E2E_ENV = [
  "XDG_CONFIG_HOME",
  "XDG_STATE_HOME",
  "XDG_DATA_HOME",
  "CHASSIS_TEST_ROOT",
];

/**
 * Local outputs a run may write outside `e2e/.tmp`: Playwright's reports, the UI build, the
 * dependencies and the venv. Anything else the git tree shows is a leak.
 */
const LOCAL_OUTPUTS = [
  "frontend/e2e/.tmp/",
  "frontend/test-results/",
  "frontend/playwright-report/",
  "frontend/blob-report/",
  "frontend/node_modules/",
  "frontend/dist/",
  "frontend/.eslintcache",
  "backend/.venv/",
  "backend/node_modules/",
];

interface Snapshot {
  /** Every watched file: absolute path, `sha256:size:mtimeMs` (a write changes it). */
  files: Record<string, string>;
  /** The git entries outside the local outputs, as `status path` lines. */
  tree: string[];
}

function inside(path: string, folder: string): boolean {
  return path === folder || path.startsWith(folder + sep);
}

/** The watched folders: the runner's real chassis files, plus whatever `E2E_GUARD_PATHS` names. */
function watchPaths(): string[] {
  const extra = (process.env.E2E_GUARD_PATHS ?? "")
    .split(delimiter)
    .map((path) => path.trim())
    .filter(Boolean);
  return [
    resolve(homedir(), ".config/chassis"),
    resolve(homedir(), ".local/state/chassis"),
    ...extra,
  ];
}

function digest(path: string): string {
  const info = statSync(path);
  const hash = createHash("sha256").update(readFileSync(path)).digest("hex");
  return `${hash}:${info.size}:${Math.trunc(info.mtimeMs)}`;
}

function watch(folder: string, found: Record<string, string>): void {
  if (!existsSync(folder)) {
    return;
  }
  if (!statSync(folder).isDirectory()) {
    found[folder] = digest(folder);
    return;
  }
  for (const name of readdirSync(folder)) {
    watch(resolve(folder, name), found);
  }
}

function watched(): Record<string, string> {
  const found: Record<string, string> = {};
  for (const path of watchPaths()) {
    watch(path, found);
  }
  return found;
}

/** The git tree outside the local outputs. A folder that is not a checkout has nothing to show. */
function tree(): string[] {
  let out: string;
  try {
    out = execFileSync(
      "git",
      ["-C", REPO, "status", "--porcelain=v1", "--ignored=matching"],
      { encoding: "utf8" }
    );
  } catch {
    return [];
  }
  return out
    .split("\n")
    .map((line) => line.trimEnd())
    .filter(Boolean)
    .filter((line) => {
      const path = line.slice(3).split(" -> ").at(-1) ?? "";
      if (LOCAL_OUTPUTS.some((local) => path.startsWith(local))) {
        return false;
      }
      return !path
        .split("/")
        .some((part) => part === "__pycache__" || part === ".pytest_cache");
    });
}

/** The environment `server.sh` will inherit: a leftover pointing at the real files stops the run. */
function checkEnvironment(): void {
  const outside: string[] = [];
  for (const name of E2E_ENV) {
    const value = process.env[name]?.trim();
    if (value && !inside(resolve(value), TMP)) {
      outside.push(`${name}=${value}`);
    }
  }
  const keyring = process.env.CHASSIS_KEYRING?.trim();
  if (keyring && keyring !== "memory") {
    outside.push(`CHASSIS_KEYRING=${keyring}`);
  }
  if (outside.length > 0) {
    throw new Error(
      `e2e: the environment points outside ${TMP}: ${outside.join(", ")}. ` +
        "Start the suite from a clean shell: server.sh sets its own folders."
    );
  }
}

/** Before the server exists: refuse a leaking environment, then remember what may not change. */
export async function setup(): Promise<void> {
  checkEnvironment();
  const snapshot: Snapshot = { files: watched(), tree: tree() };
  mkdirSync(TMP, { recursive: true });
  writeFileSync(SNAPSHOT, JSON.stringify(snapshot, null, 2));
}

function differences(before: Snapshot): string[] {
  const changed: string[] = [];
  const now = watched();
  for (const [path, digestBefore] of Object.entries(before.files)) {
    if (!(path in now)) {
      changed.push(`removed  ${path}`);
    } else if (now[path] !== digestBefore) {
      changed.push(`changed  ${path}`);
    }
  }
  for (const path of Object.keys(now)) {
    if (!(path in before.files)) {
      changed.push(`created  ${path}`);
    }
  }
  const treeBefore = new Set(before.tree);
  const treeAfter = new Set(tree());
  for (const line of treeAfter) {
    if (!treeBefore.has(line)) {
      changed.push(`git      ${line}`);
    }
  }
  for (const line of treeBefore) {
    if (!treeAfter.has(line)) {
      changed.push(`git gone ${line}`);
    }
  }
  return changed;
}

/** After the last test: anything written outside `e2e/.tmp` fails the run. */
export async function teardown(): Promise<void> {
  if (!existsSync(SNAPSHOT)) {
    return;
  }
  const before = JSON.parse(readFileSync(SNAPSHOT, "utf8")) as Snapshot;
  const changed = differences(before);
  if (changed.length > 0) {
    throw new Error(
      "e2e: the run wrote outside e2e/.tmp:\n" +
        changed.map((line) => `  ${line}`).join("\n") +
        "\nA test must never touch the real config, state or a project folder."
    );
  }
}
