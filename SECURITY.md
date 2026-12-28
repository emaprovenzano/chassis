# Security

chassis runs coding agents on your machine, with your own permissions. This page says what it
protects you from, what it does not, and how to report a problem.

## What chassis protects

- **A project you have not trusted.** A new project is Restricted: agents ask before they edit or
  run a command, the project's own checks never run, and Claude Code and OpenCode do not load its
  hooks, MCP servers or permission rules. Any other agent does not start when chassis cannot keep it
  from loading them.
- **The memory.** Only lead sessions write the project memory; changes to your own memory wait for
  your confirmation. The file tools of the agents are refused on both, and on your other projects.
- **The server.** It listens on your machine only and asks for a login.

## What chassis does not protect

- **There is no sandbox.** An agent runs as you. A command you approve can do anything you can do.
- **A trusted project.** Workers act on their own there: they edit files and run commands without
  asking. The rules on memory and on other projects bind the agents' file tools, not a shell command.
  Trust only folders whose origin you know.
- **The agents and their models.** What an agent reads is sent to its provider, and text in a file or
  a web page can mislead a model.
- **Other programs that already run as you.**
- **A hostile program on another port, together with your browser.** Browsers send a login cookie to
  every port of the same host name. If a program of another user, or a container, listens on this
  machine and a page takes your browser to `chassis.localhost` on its port, it can read the login of
  chassis. Do not open that address on a port that is not chassis's.

## Report a vulnerability

Please do not open a public issue. On GitHub, open the *Security* tab of this repository and choose
*Report a vulnerability*: only the maintainers see it. Say which version you use and how to reproduce
the problem.

While chassis is in alpha, only the latest release gets fixes.
