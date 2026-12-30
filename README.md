<p align="center">
  <img src="docs/brand/banner.png" alt="chassis — One local workbench for your coding agents">
</p>

<p align="center">
  <a href="LICENSE"><img alt="Licence: Apache-2.0" src="https://img.shields.io/badge/licence-Apache--2.0-f2b04c"></a>
  <img alt="Python 3.12+" src="https://img.shields.io/badge/python-3.12%2B-171717">
  <img alt="Status: alpha" src="https://img.shields.io/badge/status-alpha-959595">
</p>

<p align="center">
  <a href="#why">Why</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#install">Install</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#commands">Commands</a>
</p>

# chassis

**One local workbench for your coding agents.** Start Claude Code, OpenCode, Codex, Antigravity and
other agent CLIs from one window, follow every session side by side, and let them share one project
memory that lives in your repo.

![chassis: a lead session reporting on the work of its two workers](docs/screenshots/chat.png)

> **Status: alpha.** Linux is used every day. macOS and Windows pass the unit tests in CI and are
> otherwise untested.

## Why

Agent CLIs are good at one session in one terminal. Real work is several sessions at once: one that
plans, a few that code, and the notes that should outlive all of them. chassis gives you that:

- **Every agent in one place.** Claude Code, OpenCode, Codex and Antigravity are verified. Gemini CLI, goose,
  Qwen Code, Copilot, Kimi, Cursor, Junie and any other [ACP](https://agentclientprotocol.com) agent
  can be set up as connections too; they are not verified yet.
- **A lead and its workers.** A lead session plans and hands each job to a worker
  session, checks the report and closes it. Small changes it makes itself, with your approval.
  At most four workers run at once.
- **Memory that stays with the project.** Decisions, open work and context are plain Markdown in
  the project's `.chassis/` folder, under git. When a session ends, chassis reads it and saves what
  is worth keeping. Your own memory (who you are, how you like to work) is only ever proposed: you
  confirm it.
- **You decide how much to trust.** In a restricted project agents ask before they act. In a trusted
  one, workers run on their own and you choose how each session works: Ask, Accept edits (where the
  agent has it) or Auto. In Auto, Claude Code and Codex use their own reviewer for risky actions
  when your account and model offer it; without a reviewer, Auto never asks. chassis does not
  sandbox agents: they run as you.
- **Files in the chat.** Drop, paste or pick images, PDFs and any other file: the agent gets a local
  copy it can open.
- **Questions you answer with a click.** When an agent needs a decision, its questions show above
  the message box, with options to choose from and room for your own answer.
- **Your plan at a glance.** The sidebar shows the 5-hour window of a Claude plan, or the balance
  of a DeepSeek key.

### One memory, every agent

What one agent learns, the next one reads, whoever made it. Tell a Claude session "every API error
returns `{"error": {"code": "...", "message": "..."}}`, save it": tomorrow an Antigravity session
asked to add an endpoint reads the same rule from `.chassis/context/conventions.md` before it
writes a line. The memory is plain Markdown in git: you can read it, edit it and review its history.

![The project memory: the project file, the context files and the user's own memory](docs/screenshots/memory.png)

### A lead that delegates

The lead writes a spec for each job, starts a worker on it in its own git worktree, and talks to it
over a channel: you approve the first message, then follow every exchange.

## Quick start

```sh
uv tool install 'chassis-ai[app]'   # or use the install scripts below
cd ~/my-project
chassis init                               # writes .chassis/, asks the git rules and the checks, registers the project
chassis                                    # starts the server and opens the app (this project if registered)
```

## First run

The first time chassis opens (no `[user] onboarded` in `config.toml`, and no user name with a
connection already set), a six-step welcome walks you through it. Every step writes through the
same settings you can change later, and "Skip for now" keeps the defaults.

1. **Memory:** the two memories explained, and an optional backup repository; "Next" creates your
   user memory. If you already have a chassis memory, restore it from a repository or a `.bundle`
   file instead.
2. **You:** your name, the language (a dropdown) and the theme, the last two applied at once. They
   are saved in your user memory (`profile.md`, Identity), so they are backed up and come back with
   a restore: after one, this step starts with what the memory holds.
3. **Agents:** Claude Code, OpenCode and Codex, each ready, to connect (the command to sign in
   with, then "Check again", or "Connect it here") or not installed. You tick the ones you want to
   use (none is ticked for you). Nothing is linked until "Next": then each ticked agent gets its
   connection and its models, an unticked one loses its connection, and the step moves on when all
   are done.
4. **Models:** two required choices among the agents you ticked: the agent and model a new
   conversation starts on, and the agent and model that write the automatic memory notes
   (Settings > Memory).
5. **First project:** a folder with your code, or a new one. Git rules and checks take the
   recommended values.
6. **Ready:** a summary, and a suggestion (on by default) to extract the context of the project to
   start building chassis' memory; it costs tokens, so you choose the model. With it on, the
   project opens on its home with a message already in the composer, not sent (no session is created):
   for a project with files it asks the agent for a general overview of what would go where in the
   context before writing anything; for an empty one it starts from the vision. You read it, pick
   the model, edit it and send. The unsent message is kept as the home's draft. With it off the
   project just opens.

Current installs (a user name and at least one connection already set) never see it.

## Install

You need `git` and [`uv`](https://docs.astral.sh/uv/) (Python 3.12 or newer; uv uses the one on
your system or fetches one), plus the agents you want to use:

- **Claude Code:** the `claude` command, signed in, and Node.js 22 or newer with npm. chassis
  installs the ACP adapter once, at the first session.
- **OpenCode:** the `opencode` command.
- **Codex:** the `codex` command, signed in (`codex login`), and Node.js with npm.
- **Antigravity:** the `agy` command, signed in.

Linux and macOS (installs `uv` if it is missing, then chassis; no sudo). On Linux it asks whether
you want the chassis app or chassis in your browser (default: the app):

```sh
curl -LsSf https://raw.githubusercontent.com/emaprovenzano/chassis/main/install.sh | sh
```

Windows (PowerShell):

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/emaprovenzano/chassis/main/install.ps1 | iex"
```

The scripts say what they do before doing it, and add chassis to your applications menu (the Start
menu on Windows, `~/Applications` on macOS). To update, run `uv tool install --upgrade
'chassis-ai[app]'`; after a manual install, `chassis desktop install` adds the menu entry.

**The app.** The `app` extra installs [pywebview](https://pywebview.flowrl.com/), so chassis opens
in its own app. On Linux it brings the Qt web engine (about 540 MB); on macOS and Windows it uses
the system web view and is small. Without the extra (`uv tool install chassis-ai`), or with
`chassis start --browser`, chassis opens in your browser at `http://chassis.localhost:8765`.

On Linux the app also needs system libraries (X11 or Wayland, OpenGL, fonts, NSS) and a program for
the folder picker (`zenity` or `kdialog`) that a desktop install has but a minimal one (a container,
a server) does not. `chassis doctor` lists every missing one in a single run, with the install
command for your distribution (Fedora `dnf`, Debian and Ubuntu `apt`, Arch `pacman`); `chassis`
runs the same check before it starts the server, and stops there if something is missing. chassis never installs system packages itself:
run the command it prints, then `chassis` again, or use `chassis start --browser`. If the app
dies at start for another reason, `chassis` stops the server it just started, says why (from
`<state folder>/window/window.log`) and suggests `--browser`. With no browser either, `chassis
open` prints the address with its one-time login code (valid for 20 seconds).

### From source

```sh
git clone https://github.com/emaprovenzano/chassis.git
cd chassis/backend
scripts/build-ui.sh                  # builds ../frontend (needs Node.js) into the package
uv tool install --editable '.[app]'  # leave out [app] to use chassis in the browser
chassis doctor                       # with [app]: the system libraries the app needs (Linux)
chassis desktop install              # adds chassis to your applications menu
```

The same choice as above: with `[app]` chassis opens in its own app and `chassis doctor` says what
the system is missing; without it, chassis opens in your browser.

## How it works

```
  chassis app or browser
          │  chassis.localhost:8765, login by one-time code
          ▼
  chassis server (Python, on the loopback address only)
          │  ACP: one agent process per session
          ▼
  agent CLIs ─── chassis-mem tools (MCP) ───▶ <project>/.chassis/
  Claude Code, OpenCode, …                    memory, context, specs (Markdown, in git)
```

- The server listens on the loopback address only. The app window gets in with a one-time code
  it makes itself, so the code never appears in the command line of a chassis process. A browser
  gets its code in the address it is opened with: other users of the machine can read it from the
  process list for up to 20 seconds, and a remote login (not supported yet) will need something
  stronger. The login lasts seven days.
- Agents read and write memory through the `chassis-mem` tools, never with their file tools. The
  rules they follow are generated into the project and are the same for every agent.
- `chassis stop` refuses while a session is in a turn (`--force` overrides), saves the sessions'
  notes into memory, then exits; the chassis app closes with it. Closing the app asks first,
  then does the same.

## Commands

| Command | What it does |
|---|---|
| `chassis` | start the server if needed and open the project of this folder |
| `chassis init` | set a folder up as a chassis project, or repair one |
| `chassis start [--browser]` / `stop` / `restart` / `status` | run the server |
| `chassis open [--browser]` | open the running server |
| `chassis doctor` | check that the app can start here (Linux: the system libraries) |

Memory can be backed up to one private git repository (a branch per memory) or to a single
`.bundle` file, and restored on another machine: `chassis mem export`, `backups`, `restore`, or
Settings > Memory > Backup.

The full reference (every command, memory, settings, permissions, known limits) is in
[`backend/README.md`](backend/README.md).

## Uninstall

`chassis purge` removes everything chassis wrote on this machine: its config, data and state
folders, the desktop launcher, and in every registered project what `chassis init` added plus the
project's `.chassis/` memory. It never touches the agents' own logins (`~/.claude`, `~/.codex`,
OpenCode), your project files, git history or the backup repository. It lists every path and
shows, for each memory, whether it is backed up; type `purge` to confirm. Try `chassis purge
--dry-run` first. To remove the program and keep the data, run `chassis desktop uninstall` before
`uv tool uninstall chassis-ai`.

## Known issues

- **Linux, an agent hangs at start (OpenCode most often):** the inotify instances of your user are used up (other programs hold them too). `chassis doctor` says how many are free. Raise the limit: `echo fs.inotify.max_user_instances=1024 | sudo tee /etc/sysctl.d/90-inotify.conf && sudo sysctl --system`.
- macOS and Windows pass the unit tests in CI but are not used every day yet: reports are welcome.
- More limits, with their reasons, are in [`backend/README.md`](backend/README.md#known-limits).

## Repository

- `backend/`: the `chassis` command and server (Python, FastAPI), published as `chassis-ai`
- `frontend/`: the UI (React, TypeScript, Vite), built once and shipped inside the package
- `contract/`: the HTTP API and event schemas both sides share
- `docs/brand/`: app icon, README banner, and [brand identity sheet](docs/brand/brand-identity.png)

chassis is designed and maintained by enzinodev, and written with the help of Claude (Anthropic).

Claude Code is Anthropic software, used under Anthropic's own terms; chassis does not include or
redistribute it.

## Licence

Apache-2.0, see [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE).
