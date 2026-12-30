# chassis

**One local workbench for your coding agents.** Start Claude Code, OpenCode, Codex, Antigravity and
other agent CLIs from one window, follow every session side by side, and let them share one project
memory that lives in your repo.

![chassis: a lead session reporting on the work of its two workers](https://raw.githubusercontent.com/emaprovenzano/chassis/main/docs/screenshots/chat.png)

> **Status: alpha.** Linux is used every day. macOS and Windows pass the unit tests in CI and are
> otherwise untested.

- **Every agent in one place.** Claude Code, OpenCode, Codex and Antigravity are verified; any other
  [ACP](https://agentclientprotocol.com) agent can be set up as a connection.
- **A lead and its workers.** A lead session plans, hands each job to a worker session, checks the
  report and closes it.
- **Memory that stays with the project.** Decisions, open work and context are plain Markdown in the
  project's `.chassis/` folder, under git. What one agent learns, the next one reads.
- **You decide how much to trust.** In a restricted project agents ask before they act. In a trusted
  one, workers run on their own and you choose how each session works: Ask, Accept edits (where the
  agent has it) or Auto. chassis does not sandbox agents: they run as you. The server listens on
  your machine only.
- **Files and questions in the chat.** Attach images, PDFs and any other file, and answer an agent's
  questions with a click.

## Install

You need `git`, [`uv`](https://docs.astral.sh/uv/) and at least one agent CLI, installed and signed
in. Claude Code and Codex also need Node.js with npm (22 or newer for Claude Code).

```sh
uv tool install 'chassis-ai[app]'   # chassis in its own app window
uv tool install chassis-ai          # or: chassis in your browser
```

On Linux the app brings the Qt web engine (about 540 MB) and needs a few system libraries:
`chassis doctor` lists the missing ones, with the command that installs them.

## Start

```sh
cd ~/my-project
chassis init    # sets the folder up as a chassis project
chassis         # starts the server and opens chassis
```

The first time, a short welcome helps you connect your agents and choose the models.

To update, run `uv tool install --upgrade 'chassis-ai[app]'` (without `[app]` if you use the
browser).

## More

- [Full README](https://github.com/emaprovenzano/chassis#readme): how it works, install scripts,
  uninstall, known issues
- [Command reference](https://github.com/emaprovenzano/chassis/blob/main/backend/README.md)
- [Report a problem](https://github.com/emaprovenzano/chassis/issues)

Claude Code is Anthropic software, used under Anthropic's own terms; chassis does not include or
redistribute it.

Licence: Apache-2.0.
