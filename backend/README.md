# chassis — backend

Backend for Chassis, a local web workbench over agent CLIs such as Claude Code and OpenCode: one UI and one shared project memory for the sessions they run. The server binds to
`127.0.0.1` only and requires a login (a one-time code exchanged for a session cookie) plus Host/Origin checks.

## Install

The UI is built once and shipped inside the package (`src/chassis/static/`, gitignored):

```sh
scripts/build-ui.sh                 # npm ci if needed, npm run build, copy dist/ into the package
uv tool install --editable .          # puts `chassis` in ~/.local/bin
uv tool install --editable '.[app]'   # the same, plus the chassis app (see "Standalone window")
```

After a UI change, run `scripts/build-ui.sh` again and restart chassis; the editable
install picks the new files up. With the app extra, `chassis desktop install` adds the menu entry.
While developing the UI, `CHASSIS_UI_DIR=../frontend/dist` serves a
build from another folder. Without any UI the server answers `503` with a short page.

## Run

One table, one pattern: `chassis <verb> [--root PATH]`. Every command that acts on a project
takes `--root`; without it the project is discovered from the current directory (`CHASSIS_ROOT`
wins). `chassis` alone is `chassis start`.

| Command | What it does |
|---|---|
| `chassis start [--root P] [--port N] [--browser] [--no-browser] [--no-build] [--log quiet\|info\|verbose] [-v]` | start the server if needed, register the project, log in and open it: in the chassis app when the `app` extra is installed, else in the browser (`--browser` forces the browser; `--app` is an accepted no-op from earlier versions). From an editable checkout it rebuilds the UI first when the `frontend` sources are newer than the packaged build; an installed package never builds (`--no-build` skips it). `--log` sets how much `server.log` keeps and is saved in `config.toml`; `-v` = `--log verbose` |
| `chassis stop [--force]` | controlled stop: sessions in a turn refuse it (a terminal is asked, otherwise exit 1 and `--force`); then the sessions are extracted into the memory (60 s at most; the rest is extracted at next start) and the server exits. Stopping nothing is a success and says so |
| `chassis restart [--force] [start options]` | the same `stop`, then `start` |
| `chassis status [--json]` | server (pid, port, uptime, URL), projects, sessions per state, how many stale/orphan items to clean |
| `chassis open [--root P] [--browser]` | open the running instance (the app by default, as `start`); plain `open` never starts the server (`open --app`, kept for older launchers, starts it when stopped) |
| `chassis serve [--port N] [--log-level info\|debug\|warning]` | the server in the foreground (what `start` runs detached as) |
| `chassis sessions [--root P \| --all] [--json]` | what chassis started: id, project, kind, state (`running`, `waiting`, `idle`, `finished`, `stale`, `orphan`), age, last activity |
| `chassis sessions close <id> \| --stale \| --all [--yes] [--dry-run] [--json]` | close sessions: a running session is closed by the server that owns it (`POST /api/p/<id>/runs/<run_id>/stop`), never by killing the server's children; a run whose process is gone is only marked done. `--all` asks first unless `--yes` |
| `chassis mem push [--user\|--project]` | push the memory repos to their git remotes |
| `chassis mem export FILE` | write every memory into one backup file (`.bundle`), replacing FILE |
| `chassis mem backups SOURCE` | list the memories in a backup repository (a git address) or a `.bundle` file |
| `chassis mem restore SOURCE [--all] [--user] [--project ID]` | restore from a backup; never overwrites (see "Memory backup") |
| `chassis mem check [--scope user\|project]` | read-only checks of the memory files |
| `chassis mem mcp` | the `chassis-mem` MCP server on stdio |
| `chassis init [PATH] [--root PATH] [--dry-run] [--yes]` | set a folder up as a chassis project, or repair one |
| `chassis deinit [--yes]` | remove what `init` added; the meta folder is kept |
| `chassis token --reset` | sign out everywhere: end every browser login (app and browsers) and replace the server token |
| `chassis worktrees [--root P \| --all] [--json]` | one row per worktree of a project: project, folder, branch, size and `open` or `archived`, then the total |
| `chassis worktrees remove <S-NNNNN> [--root P]` | remove the worktrees of a spec without archiving it; exit 1 if any worktree was kept |
| `chassis doctor` | check that the app can start here: on Linux, every missing system library of the Qt engine and the command that installs them (exit 1 when something is missing) |
| `chassis desktop install\|uninstall` | add or remove the applications menu launcher (Start menu on Windows, `~/Applications` on macOS) and its icons |

Closing the chassis app (the default way `chassis start` opens) asks "Shut down chassis?" and, on yes, runs the same forced controlled stop; the app closes itself when the server is gone. Closing a browser tab does nothing (browsers give no reliable close signal): use `chassis stop` or the app menu.

Output: one fact per line, status word first (`ok`, `running`, `stopped`, `warn`, `error`; the
session list uses `idle` and `waiting` too), columns aligned, colour only when stdout is a
terminal and `NO_COLOR` is unset. Error lines go to stderr. `--json` prints the same facts as JSON.

Hidden aliases, kept for one release and absent from `chassis --help`: `launch` (= `start`) and
`memory` (= `mem`).

Exit codes: `0` ok, `1` error (a build failed, a session could not be closed, a push failed…),
`2` usage error, discovery failure or a refused `init`, `3` the server is not running
(`status`, `open`, `sessions close` of an SDK session). `chassis stop` on a stopped server is `0`.

```sh
chassis                     # start the server if needed, open this project (app, else browser)
chassis --root ~/proj       # the same for another folder
chassis --browser           # open it in the browser instead of the chassis app
chassis status | stop       # what is running / stop it
chassis sessions            # what chassis started
chassis sessions close --stale --dry-run
chassis serve               # run the server in the foreground (what `chassis` starts detached)
```

There is **one server per user** on a fixed port (`8765`, or `server.port` in
`~/.config/chassis/config.toml`) and one tab per project inside the chassis page itself (a strip with Home and the open projects,
`Ctrl+Alt+1..9` or `Alt+Shift+1..9` to switch, `Ctrl+Alt+W` or `Alt+Shift+W` to close; it works the
same in a browser tab and in the installed app, whatever the browser). Each project runs in its own
frame and keeps its state while another tab is active; the open tabs are restored on reload.
`chassis` starts the
server detached (its log is `~/.local/state/chassis/server.log`) and opens `/p/<id>` when the folder
is a registered project, otherwise the projects home (`/`). It only opens the app: it never sets a
folder up or registers it.

**Address.** chassis lives at `http://chassis.localhost:<port>` (`*.localhost` is loopback by
definition), so the session cookie belongs to that name alone and is not sent to any other app on
`127.0.0.1`. Every URL chassis prints or opens uses it. A browser page load with a login code on
`127.0.0.1` or `localhost` is redirected there with the code kept. The server listens on `127.0.0.1`
and on `::1` (same port, nothing else); without IPv6 it listens on `127.0.0.1` alone and writes a
warning to `server.log`. The CLI keeps talking to `127.0.0.1`. If a webview or browser cannot
resolve `*.localhost`, set `ip_urls = true` under `[server]` in `config.toml` (the one fallback
flag; off by default): every URL is then `http://127.0.0.1:<port>` and the cookie is shared with
the other apps on `127.0.0.1`. Restart the server after changing it.

- Setting a folder up and registering it is `chassis init` (it registers the project when it is
  done) or the add-project dialog of the app; `chassis` and `chassis open` never do it.
- The project registry is `~/.config/chassis/projects.toml` (ids, names, paths). Deleting it loses
  nothing that adding the projects again does not restore. A project whose folder is gone stays
  listed as unavailable (Remove / Locate on the home page).

**Login.** `chassis` writes a one-time code (single use, 60 s, stored hashed in
`~/.local/state/chassis/login-codes/`) and opens `/?code=...`; the server exchanges it for a session
cookie (`chassis_token_<port>`, 7 days, host `chassis.localhost`, only its hash is stored in `sessions.json`) and redirects to
a clean URL. The session cookie is the only way the UI authenticates: the static server token is
not accepted in a URL or a cookie (an internal header only). Sessions survive a server restart. No
token or code is ever printed or logged.
`chassis token --reset` signs out everywhere: every login ends, open pages stop receiving within a few
seconds, and the next `chassis open` signs in again.

Project routes are `/api/p/<id>/...` and `/ws/p/<id>/...`; the global ones are `/api/projects`,
`/api/events` (server-sent events: running and "your turn" counts per project), `/api/me`,
`/api/app-settings`, `/api/health` and `/api/server/shutdown`. The sessions chassis launches reach
the memory, todo and channel tools over MCP at `/mcp/` (loopback, one bearer token per session).

`chassis mem mcp` with no arguments serves the memory of the project found from the current
directory, with the staging queue in the project's state folder
(`~/.local/state/chassis/projects/<id>/staging.sqlite`); `--root`, `--meta-dir` and `--staging` override.

Per-project machine state (runs, staging, trash, worktrees) lives in
`~/.local/state/chassis/projects/<id>/`; project content stays in the meta directory. App settings live in `~/.config/chassis/config.toml` (`XDG_CONFIG_HOME` respected),
project settings (badge colour, git conventions, checks) in the meta folder's `chassis.toml`:

```toml
[user]
name = "Ada"                      # greeting; default: the OS user name
language = "it"                   # chosen in Settings > chassis
editor = "code"                   # the session card's "open in editor"; default: the first of
                                  # code, codium, cursor, zed, subl found on PATH

[server]
port = 8765
log_level = "info"                # quiet | info | verbose (chassis start --log)
ip_urls = false                   # true: URLs use 127.0.0.1 instead of chassis.localhost

[usage]
statusline_file = "/path/to/limits"   # optional: a file your own script writes, see below
```

**Usage.** The footer shows what each connection has used. Which source applies comes from the
harness row (`usage` in `harnesses.toml`) and from the endpoint host, never from a connection name.
`/api/usage` answers at once with the last known figures and reads the sources that are due in the
background (`refreshing` is true until the read ends). The last good figures of every source are
kept in `<state>/usage.json`, so they come back after a restart marked stale until the first good
read of the process:

- Claude Code on its own account: the plan windows (5 hours, week), taken from the rate-limit lines
  the agent sends during a session. They show after the first turn that carries one, and the last
  values stay in `<state>/usage.json`, marked stale, after a restart. If you set `statusline_file`,
  chassis also reads that file: one line, `five five_reset_epoch week week_reset_epoch`. Nothing
  reads a statusline file unless you set this key.
- A connection whose endpoint is `api.deepseek.com`: the account balance.
- OpenCode: the report of `opencode stats`.

Three levels, in `~/.config/chassis/connections.toml` (one `[connections.<id>]` table each):

- a **harness** is the agent CLI that does the work (Claude Code, OpenCode, Codex, Gemini CLI…);
  the packaged table is `harnesses.toml` and `GET /api/harnesses` lists it with what is missing on
  this machine;
- a **connection** is one setup of a harness: executable, config dir, an endpoint (Claude Code
  only) and a key held by name. "Claude Code on Anthropic" and "Claude Code on DeepSeek" are two
  connections of one harness;
- a **model** belongs to a connection.

Chassis keeps no list of models, efforts or capabilities. It starts the agent once without a prompt
(`initialize`, then `session/new` in `<state>/probe/`) and reads what the agent advertises: its
models, the effort values of each model, its permission modes and whether it can fork or resume a
session. The last good answer of each connection is kept in `<state>/models_helper.json` and shown,
marked stale, when the agent cannot be asked. An agent with no model option gets no model: the
session starts on the agent's own choice. The probe runs in a short-lived child process, which is
also the only code that reads a connection's key.

Connections are added in Settings > Providers: Claude Code on its login, an OpenCode agent, or
Claude Code on a Claude-compatible server with an API key (DeepSeek, GLM, Kimi…). The key lives in
the OS keyring or comes from a command you write; it is never written to a file, returned by an API
or logged.

### Other ACP agents

An agent that speaks ACP but has no row chassis knows is added by hand in
`~/.config/chassis/connections.toml`; Settings > Add connection does not offer it, because the
wizard does not ask for the program and its arguments:

```toml
[connections.my-agent]
label = "My agent"
harness = "custom-acp"
executable = "my-agent"
args = ["acp"]
```

`harness = "custom-acp"` is the generic harness row: `executable` is the program, `args` its
arguments.

## Checks

A worker's checkpoint runs the project's `[[checks]]` commands in its worktrees. A command is
started through the system shell: `/bin/sh -c` on Linux and macOS, `cmd.exe /c` on Windows. Write
the command for that shell; a command that must run everywhere can call a script
(`python scripts/check.py`) instead.

## Init

```sh
chassis init [PATH] [--dry-run] [--yes]
chassis deinit [--yes]
```

`init` is deterministic (no AI, no network) and only runs when you ask. It prints the plan and asks
before writing; `--dry-run` only prints it. It never overwrites: existing files get a marked
`<!-- chassis:begin -->` block or a merged key, anything you edited by hand is listed and left alone,
and running it again on an initialised project only recreates what is missing.

- A git repo becomes the root, with project memory in its own git repo `.chassis/` (the only
  folder chassis adds to your repo; it holds `chassis.toml` with the project id and `memory/`). Runs,
  the memory queue and worktrees
  are machine state and live outside the repo, in `~/.local/state/chassis/projects/<id>/`, so
  moving the folder keeps them.
- A folder that is not a git repo but holds git repos becomes the root; the project's memory is
  always its `.chassis/` folder, a `chassis.toml` with the project id.
- It refuses `/`, your home folder, its parents and system folders; a folder with more than 10 git
  repos (like `~/code`) needs `--yes` after a warning.
- It writes the `.chassis/` meta, a block in `.git/info/exclude` (`.chassis/`),
  the `chassis-mem` server in `.mcp.json` and `opencode.json`, and a block in `CLAUDE.md` and
  `AGENTS.md`. Files with comments (JSONC) are not edited; the plan says what to add by hand.

`deinit` removes those blocks, entries and the generated `instructions.md`, and prints the paths of
`.chassis/` and of the state folder, which it never deletes.

## Memory, settings and instructions

Three kinds of content, each with its own place and owner:

- **Settings** are values. App-level ones live in `~/.config/chassis/config.toml` (`[user] name,
  language, editor`, `[memory] remote, push`, `[defaults.git]`); project ones in the meta `chassis.toml`
  (`[git] branch_pattern, commit_style, merge, push`, `[[checks]] repo, cmd`). A missing
  key means no rule. `chassis init` asks for the git conventions and the checks (it suggests commands
  found in `pyproject.toml` / `package.json` and never runs them); `--yes` takes `[defaults.git]`.
- **User memory** is a git repo at `~/.config/chassis/memory/` with two fixed-schema files,
  `profile.md` (Identity / Environment / Tools and accounts / Expertise) and `preferences.md`
  (Communication / Work style / Safety); project memory gets a fixed-schema `project.md` with one
  section, Purpose: the vision of the project, nothing else. The components go to
  `context/architecture.md` and the project conventions to `context/conventions.md` (created by
  `chassis init`, read at every session start like `project.md`). An older `project.md` that still has
  the Components and Project conventions sections is accepted as it is; `chassis mem check` says it
  holds more than the vision and the lead moves the content when you ask. New files always
  get English headings; the validator also accepts the Italian ones of older projects, never a mix. Memory, context and specs are written in
  English whatever the user's language.
- **Chassis instructions** ship in the package (`chassis/instructions/en.md`, English only) and are served
  as the `chassis-mem` server `instructions`. `<root>/.chassis/instructions.md` is generated from them
  plus the project settings, and regenerated by `chassis`, `chassis init`, `chassis mem mcp` and on any
  settings change. The `CLAUDE.md` block imports it, the user files and the project files; the
  `opencode.json` `instructions` list the same files with absolute user paths (OpenCode is not known
  to expand `~`).

MCP tools take an optional `scope` (`project` by default, or `user`). `mem_list` and `mem_search`
cover both scopes. **An agent never changes user memory**: a write with `scope="user"` creates a
proposal (`~/.local/state/chassis/user-proposals.sqlite`) after the usual checks, and only the user's
Confirm in the Memory tab (queue, with a diff) applies it as one commit; a proposal made against an
older version is stale and cannot be applied. The person's own edits in the UI are direct.

`chassis mem push` pushes to the git remote and a failed push never blocks a write;
`chassis mem check` is read-only (schema and tag violations). Both are in the command table above.

With `[memory] push = "on-stop"` the server pushes the user memory and every project's meta repo when
it stops. The Memory tab shows "N commits not pushed" per store and a dismissible notice while a store
has no remote. `chassis init` in a terminal asks, once, the language and an optional remote for the user memory.
The first run of the app shows the onboarding (`[user] onboarded` in `config.toml`: `false` while
it is in progress, `true` when it ends; an install without the key that has a user name and a
connection counts as done). It asks, in this order, an optional backup repository (`[memory] backup`) or a restore (this creates
the user memory), the name, language and theme (written to `[user]` in `config.toml` and to
`profile.md` › Identity of the user memory, as `- Name:`, `- Interface language:` and
`- Interface theme:` facts, so they are backed up and restored; the browser keeps the theme it
shows), the default agent and model of a connection, and the first project. The connection
catalog (`/api/connections`, `/api/harnesses`) is served at the server level for it, because no
project exists yet.

### Memory backup

One private git repository can hold every memory (`[memory] backup = "<git address>"`, Settings >
Memory > Backup). Each memory is a branch of it: `user` for the user memory, `project/<id>` for
each project (the `[project] id` of its `chassis.toml`, which survives renames and other machines).
A store pushes its branch through a remote named `chassis-backup`, with the same rules as the
`origin` sync (fetch, rebase when behind and clean, "diverged" reported, never forced) and the same
push modes (`manual`, `on-stop`, `auto`). A project that has its own `origin` keeps syncing there
too: the backup is an extra copy. An address with a password in it is refused (use ssh or a
credential helper). The old `[memory] remote` keeps working; Settings can offer to use it as the
backup repository, and its old `main` branch stays as it is.

- **Backup file.** `chassis mem export FILE` (or Settings > Memory > Export…) writes one
  `.bundle` with every memory as its branch, built from a temporary bare repository. With
  `[memory] backup_dir = "<folder>"` the server also writes `chassis-memory.bundle` there each time
  it stops, whatever the push mode, replacing the last one atomically: a folder synced by Syncthing
  or Dropbox takes it off the machine.
- **What a backup holds.** `chassis mem backups SOURCE` (and Settings > Memory > Restore…) lists the
  branches of a repository or a bundle: the user memory, and each project by the name in its
  `chassis.toml`, with the date of its last commit. Branches that chassis did not make are ignored;
  nothing is ever deleted from a backup, including the branches of removed projects.
- **Restore.** The `user` branch becomes `~/.config/chassis/memory/` only when that folder is
  missing, empty, or holds nothing but the repository chassis made on first run (one commit, no
  changes); otherwise the restore is refused and nothing changes. A restored project memory is kept
  as waiting (`~/.local/state/chassis/memory-backup.json`); when a project is added whose folder has
  no `.chassis/` and whose name or id matches, the add flow offers to restore it into `.chassis/`
  instead of creating a new skeleton, and never into a `.chassis/` that has content. After a restore
  from an address, that address becomes the backup repository. The restore form is the same one the
  onboarding uses.

API: `GET /api/memory-backup`, `POST /api/memory-backup/push`, `/list`, `/restore`,
`GET /api/memory-backup/export` (the file as a download).

## Standalone window

`chassis open [--browser]` opens the running server: the project of this folder, else the home.
Like `chassis start` it opens a window of its own by default, in this order (`--browser` skips
straight to the default browser, step 2; the old `--app` is accepted and does nothing):

1. **The chassis window**, when the `app` extra is installed (`uv tool install 'chassis-ai[app]'`,
   or from a checkout `uv tool install --editable '.[app]'`). It is a [pywebview](https://pywebview.flowrl.com/)
   6.x window: on Linux the Qt engine (Chromium, installed by pip with the extra), on Windows
   WebView2, on macOS WKWebView. No browser extensions, no browser profile. Its cookies and local
   data live in `<state folder>/window/`, so the login lasts as in a browser; the size is
   remembered. "Open in new window" starts another window (its own process, logged in by a
   one-time code); a link to another site opens in the system browser.
2. The default browser. There is no automatic fallback from the app to the browser: an app that
   cannot start is an error (below). The app process writes its output to
   `<state folder>/window/window.log` (replaced at each start) and checks first that Qt can create
   an OpenGL context. `chassis start` / `chassis open` wait up to 20 seconds for it to report its
   page loaded; if it exits, they stop the server they started (a server that was already running
   stays), print the reason (the first line of the log that names a shared object that failed to
   load, else the OpenGL message, else the last error line) and suggest `chassis --browser`, exit
   1. An app that is only slow is not stopped: after 20 seconds the message says it has not
   reported yet and chassis keeps waiting. With `--browser` and no browser (no `xdg-open`, an
   opener that fails), `chassis` prints `open this address in your browser: <address>` with the
   one-time login code (valid for 60 seconds), leaves the server running and exits 1.

   On Linux the Qt engine needs system libraries that a minimal install (a container, a server)
   does not have. Before it starts the server, `chassis start` / `chassis open` check them with
   `ldd` on the Qt engine, its helper process and the X11 and Wayland platform plugins, and stop
   with every missing library at once and the install command for the distribution (`dnf`, `apt`
   or `pacman`, from `/etc/os-release`); chassis never runs a package manager itself.
   `chassis doctor` runs only this check. Verified on Fedora 44 and Ubuntu 24.04 minimal containers
   (41 and 43 libraries missing before, none after the printed command). `chassis start --browser`
   needs none of it.

Without the extra everything else works as before. The UI is also an installable web app (manifest
and icons are served by the app), so Chromium offers "Install chassis" by itself. `chassis open`
logs in with a one-time code and opens the project of the current folder, or the projects home
elsewhere. The launcher written by `desktop install` runs `chassis start`, so it opens the home in
the chassis window when the extra is installed and starts the server when it is stopped.

## OpenCode and non-git roots

OpenCode looks for `opencode.json` only up to the nearest git directory. In a project whose root
is a plain folder holding several repos, the `opencode.json` written by `chassis init` is seen only
when OpenCode is launched from the root, not from inside one of the repos. Claude Code finds the
root `.mcp.json` from a child repo.

## Known limits

- A browser that has no session cookie (cleared cookies, another browser profile) shows "Not
  logged in" until you run `chassis` or `chassis open`, which log it in with a one-time code.
- The rule "an agent never changes user memory" is enforced on `chassis-mem` (a `scope="user"` write
  only proposes), by the write guard of every session chassis launches (whatever the role, subagents
  included), by the deny rules `chassis init` merges into `.claude/settings.json` (and, for OpenCode,
  `permission.edit` in `opencode.json`), and by the deny rules of worker sessions. Bash, or a process
  using the user's HTTP session, can still write the files: it is a policy, not a sandbox.
- OpenCode in a plain folder holding several repos sees the root `opencode.json` only when launched
  from the root (see above).

## Environment variables

| Variable | Effect |
|---|---|
| `CHASSIS_ROOT` | the project root when `--root` is not given |
| `CHASSIS_ACP_CANCEL_GRACE_S` | seconds an agent may take to answer a cancel before chassis stops its process group (default `10`) |
| `CHASSIS_KEYRING` | `memory` selects an in-memory key store instead of the OS keyring (tests only) |
| `CHASSIS_UI_DIR` | serve the UI from another folder (development) |
| `CLAUDE_CONFIG_DIR` | where Claude Code keeps its files, when a connection sets no `config_dir` |

## Permissions

- "Always allow" remembers exactly what the card showed: the whole command, one host for a
  fetch, one tool on this project's files, or one tool; only for that session. Commands with
  shell operators, deletions and moves, network and privilege programs (`rm`, `sudo`, `curl`,
  `ssh`…), programs that run another one (`env`, `bash`, `xargs`…), `git push`, and commands that
  name a path outside the project never get it. It covers the folder the command runs in, and what
  was given in a trusted project ends when the trust does.
- In a trusted project a closed list of read-only commands (`ls`, `cat`, `git status`…, inside
  the project) runs without a card; in a restricted project they ask.
- chassis decides only about the requests an agent sends. Claude Code and Codex run some
  commands they consider read-only without asking, in any project; Antigravity and OpenCode ask
  for each.
- chassis's own tools never ask, and neither does a plain `chassis mem …` or `chassis todo …`
  command: chained, redirected or expanded by the shell, it asks like any other.
- In Auto, in a trusted project, Claude Code and Codex use their own reviewer when it is offered
  for the account and model: a request that still reaches chassis shows a card, except an edit
  inside the project. Without a reviewer, Auto never asks.
- OpenCode reads its permission mode when it starts: a new mode stops it, and the next message
  resumes the conversation. During a turn the change is refused.
- In a restricted project Claude Code and OpenCode start without the project's own settings. Any
  other agent does not start when those settings are there (`.gemini`, `.cursor`…); an agent whose
  files chassis does not know, such as a custom one, never starts there.
- A lead session writes `.chassis` documents freely (OpenCode) or with a card (other agents);
  anywhere else each write asks you. Memory and context files only through the memory tools, for
  every session.
- A session never edits files in another registered project: the write guard refuses it with
  `other_project`. Known limit: a shell command is not a file edit; the guard does not read it, and
  it goes to the user's approval card like any other command.

## UI errors

`POST /api/client-log` takes `{"path": "...", "status": 500, "message": "..."}` from the UI and
writes one `client.error` line to the server log. At most 60 lines a minute are kept; the rest are
counted and dropped. Nothing is stored.

## Develop

```sh
uv sync
uv run ruff check .
uv run pytest -q
```

`scripts/live_smoke.py` drives real sessions through the HTTP API of a running server. It spends
tokens and is for development only, never part of the test run:

```sh
uv run python scripts/live_smoke.py --project <name> --connection <id> turn approve deny resume fork
```

The steps are `turn`, `approve`, `deny`, `effort`, `tools`, `guard`, `stop`, `resume` and
`fork`; each sends one short sentence.
