# backend — inventory

What exists and must be reused. Read before creating any service, helper, model or route.
When you add, rename or remove one, update this file in the same commit. Paths are under
`src/chassis/`.

## Layout
A feature is a package: `router.py` (HTTP only) → `service.py` (rules) → `repository.py` (storage) with
`schemas.py` or `models.py` (types). `app.py`, `server.py`, `cli.py` only wire; `commands/` holds the CLI
subcommands; `init/` is `chassis init` / `deinit`. `core/` imports no feature and `engines/` no `init/` or `connections/` (tested by
`tests/test_layering.py`).

## Core utilities (`core/`)
| Name | Path | Use for |
|---|---|---|
| `git_run`, `run_git`, `git_checked`, `git_commit`, `repo_dirs`, `GitFailed` | `core/gitutil.py` | every git subprocess (no other module calls `git` itself) |
| `confine`, `PathError`, `claude_absolute` | `core/pathutil.py` | resolve a relative path under a base, refusing `..`, absolute and symlink escapes (files/ has the HTTP flavour that raises 400); a path as a Claude Code permission rule |
| `resolve_executable`, `spawn_argv`, `ExecutableNotFound` | `core/procs.py` | the one way to turn a command name into something to spawn (`which`, `cmd.exe /c` for batch files on Windows) |
| `now_iso`, `aware`, `epoch` | `core/timeutil.py` | timestamps; one `now_iso` for run logs and events |
| `as_float` | `core/coerce.py` | tolerant number parsing of untrusted JSON |
| `read`, `write`, `update`, `merge`, `replace_tables`, `write_checked`, `dumps` | `core/tomlfile.py` | read and edit TOML files keeping the other lines |
| `get`, `set_member`, `append_element`, `remove_*` | `core/jsonedit.py` | edit JSON config files in place (`.mcp.json`, `opencode.json`) |
| `config_dir`, `state_dir`, `claude_dir`, `connections_file`, `key_file`, `check_test_isolation`, `UI_LANGUAGES` | `core/userdirs.py` | the user's directories (XDG; Claude Code's own: connection `config_dir`, `CLAUDE_CONFIG_DIR`, `~/.claude`); tests refuse the real ones |
| `Settings`, `AppSettings`, `ProjectContext`, `find_meta_dir` | `core/config.py` | server-wide and per-project runtime settings |
| `read_conf`, `project_id`, `state_dir_for`, `resolve_meta` | `core/discovery.py` | find a project's meta dir and state dir |
| `ProjectConf`, `Check`, `read`, `validate_*` | `core/projectconf.py` | `.chassis/chassis.toml` (git, checks, channels) |
| `SecurityMiddleware`, `hash_token`, `is_mcp_path` | `core/security.py` | Host/Origin/token checks |
| `CodeStore`, `SessionStore` | `core/auth.py` | one-time login codes and browser sessions |
| `RequestLogMiddleware`, `RateLimiter`, `log_client_error` | `core/reqlog.py` | request log at `ai_supp`, `POST /api/client-log` |
| `event`, `register_secret`, `mask`, `RedactFilter` | `core/logs.py` | structured log lines; secrets masked |
| `watch_client` | `core/wsutil.py` | WebSocket loop that ends when the client leaves |

## Services (one per feature)
| Name | Path | Main functions |
|---|---|---|
| `SessionManager` | `sessions/manager.py` | create, send, interrupt, approve, close, fork, reopen sessions; composes `EngineLauncher` (`open` is the one start sequence), `SessionRestorer`, `ExternalResume` |
| `Session` | `sessions/session.py` | one live session: engine, run log, turns |
| `RunRegistry` | `runs/registry.py` | list, read, update runs (`<state>/runs/*.meta.json` + `.jsonl`) |
| `ChannelService` | `channels/service.py` | channels and messages between sessions (+ `channels/{events,delivery,drafts}.py` mixins) |
| `GateService` | `channels/gates.py` | run the project checks of a worker's checkpoint in its worktrees |
| `MemoryStore`, `MemoryStack`, `TodoBoard`, `StagingQueue`, `ProposalStore`, `UserMemory` | `memory/` | project memory, todo board, staged notes, user memory |
| `Files` | `files/service.py` | tree, content, diff, branches of the project repos |
| `ConnectionCatalog`, `ConnectionService` | `connections/catalog.py`, `connections/service.py` | connections (harness, executable, endpoint, key reference), models and capabilities from the probe, wizard, key checks |
| `Hub`, `ProjectRegistry` | `projects/hub.py`, `projects/repository.py` | the projects of this server |
| `UsageService`, `UsageSource` | `usage/service.py`, `usage/sources/` | picks the sources of a connection by its harness row (`usage = "claude-limits" | "opencode-stats" | "antigravity-quota"`) and its endpoint host; one class per source (`ClaudeLimitsSource`, `DeepSeekBalanceSource`, `OpenCodeStatsSource`, `AntigravityUsageSource`; the statusline file is an opt-in feed of the first); `UsageStore` keeps `usage.json` (+ `usage/router.py`) |
| `ExtractionService`, `transcript.read`, `parse`, `build`, `ask`, `queue_observations`, `write_summary` | `extraction/` | end-of-session memory extraction: triggers and cursor (`service.py`, `cursors.py`), the excerpt of a run log (`transcript.py`), the strict JSON (`parse.py`), the prompt (`prompt.py` + `prompts/extractor.md`), one question to a headless engine (`runner.py`), staging notes and `history/sessions/` summary (`output.py`); the headless session is `SessionManager.open_headless` (kind `extraction`, `EngineConfig.no_tools`: no run, no tools, not a worker) |
| `GatherService`, `scan`, `Source`, `Applier` | `gather/` | `chassis context scan\|plan\|apply`: `scan.py` finds the AI context a project already has (workspace folders, harness files, `docs/`, Claude native memory; deterministic, hashes, skip reasons), `plan.py` routes archive folders by rule and has the extraction model classify the rest into roles (strict JSON; the code maps role to target; plan file `<state>/context/plan.md`, `handled.json` keeps the hashes of what was dealt with), `apply.py` copies or converts through `MemoryStore` (never overwrites; a target with content, `todo.md` and user memory get staged notes or proposals), `service.py` ties them with the token estimates, `router.py` is `/api/context/*`, `commands/context.py` the CLI; prompts `prompts/gather-classify.md`, `prompts/gather-convert.md` |
| `apply_note`, `reject_note`, `apply_session` | `memory/review.py` | review of staged notes: apply (commit trailers `Chassis-Source: ui` + `Chassis-Origin: extraction/<session>`), edit then apply, reject, bulk by session; routes `/api/memory/staging/{id}/apply\|reject`, `/api/memory/staging/apply-session` |
| `ExternalSessions` | `external/sessions.py` | Claude sessions started outside chassis |
| `EventsBroker` | `events/broker.py` | the one push stream (`GET /api/events`) |
| `AcpEngine` | `engines/acp.py` | the one engine behind `engines/base.py`; one ACP session class, the harness quirks are in the profile |
| `Harness`, `HarnessTable`, `load_harnesses` | `engines/harnesses.py` (+ `harnesses.toml`) | the table of agent CLIs: command, requires, profile, config dir variable, usage source, resume command |
| `HarnessProfile`, `pick_profile` | `engines/profiles/` (`base`, `generic`, `opencode`, `claude`, `opencode_policy`) | what is special to one harness: command, how a connection becomes env (`endpoint_env`), session params, mode ids, rate limits, cleanup, an optional fast `list_models` (OpenCode) |

## Tools (`tools/`)
| Name | Path | Use for |
|---|---|---|
| `Tools`, `ToolContext`, `tools_for` | `tools/registry.py` | the one definition of every chassis tool and which session kind sees it (reasoning 18, worker 10) |
| `build_server_for_context` | `tools/server.py` | the MCP server that serves them |
| `McpTokenStore`, `mount_mcp`, `McpHttpApp.has_listed` | `mcp_http.py` | HTTP mount `/mcp/p/<id>/`, one bearer token per session; remembers which sessions listed the tools (`ListingServer` in `tools/server.py`), and `SessionManager._check_tools` warns once after the first turn of a session that never did |
| `disabled_mcp_settings`, `write_flag_settings`, `flag_settings_env` | `engines/settingsfile.py` | per-session Claude flag settings (isolated env, project `chassis-mem` switched off; the Claude profile adds `autoMemoryEnabled: false`) |
| `provenance`, `commit_trailers`, `source_of` | `tools/registry.py`, `memory/repository.py`, `memory/history.py` | the `Chassis-Session/Kind/Provider/Source` trailers of every memory commit, and reading them back for the history view |
| `build`, `doing` | `memory/startblock.py` | the `chassis project context` block (memory index, `## Doing` for the orchestrator, one tools-or-CLI rule; capped at 6,000 characters) that every new session gets as its first prompt block (`EngineConfig.context_block`, built in `EngineLauncher.context_block`, sent by `AcpEngineSession._prompt_blocks`; never on a resume) |
| `invoke`, `CLI_TOOLS`, `cli_commands`, `CLI_URL_ENV`/`CLI_TOKEN_ENV`/`CLI_KIND_ENV` | `tools/registry.py` | the shell CLI's one entry (`chassis mem list\|read\|search\|write\|str-replace\|append\|forget\|note`, `chassis todo list\|add\|move\|prio`): the tool rules without MCP; in a session `commands/memcli.py` posts to `<mcp url>cli` with the session token (`McpHttpApp._cli`), else runs locally as `external/cli`; the env is set by `cli_env` in `sessions/launch.py`; `cli_commands` feeds the Bash allow rules of Claude and OpenCode |
| `permission_rules`, `config_content` | `engines/profiles/opencode_policy.py` | OpenCode config for a session (permissions, `chassis-mem` entry disabled) |

## Shared helpers
| Name | Path | Use for |
|---|---|---|
| `translate_line` | `runs/translate_claude.py` | Claude log line → chassis events |
| `redact`, `Redactor` | `runs/redact.py` | remove secrets from anything logged or stored |
| `tool_kind`, `tool_title`, `tool_content`, `plan_entries` | `runs/tool_view.py` | how a tool call is shown (shared by both engines) |
| `read_tail`, `scan` | `runs/tail.py` | read the end of a run log |
| `RunLog` | `sessions/runlog.py` | append events to a run log |
| `guard`: `denied_reason`, `acp_denied_reason` | `engines/guard.py` | the write guard of both engines |
| `JsonRpcClient`, `StdioAgent` | `acp/jsonrpc.py` | ACP over stdio |
| `keyring_store` | `connections/keyring_store.py` | system keyring (named so it never shadows `keyring`) |
| `Preset`, `find`, `endpoint_url` | `connections/presets.py` | the providers (vendors) chassis already knows (endpoints; never the model list) |
| `probe`, `HarnessFacts`, `probe_dir` | `engines/probe.py` | the one probe: `initialize` + `session/new` + the effort option of each advertised model, no prompt; models, efforts, modes and capabilities of any harness |
| `FactsCache` | `connections/facts.py` | the last probe of each connection, asked at most once an hour |
| `ModelsSnapshot` | `connections/models_snapshot.py` | `models_helper.json`: per connection, the models, efforts and capabilities of the last good probe |
| `key_status`, `secret_payload` | `connections/keys.py` | key checks that go through the probe child |
| `run_probe` | `connections/probe.py` | the child process behind `chassis provider-probe` (`harness`, `models`, `test`, `status`, `balance`): the only code that resolves a connection's key |
| `view`, `update` | `appsettings/service.py` | app-level settings (`config.toml`) behind `/api/app-settings` |
| `check_directory`, `schema_for` | `memory/check.py`, `memory/schema.py` | memory file checks |
| `capture`, `MemoryStore.capture_external` | `memory/external.py`, `memory/repository.py` | commit what changed under `memory/` and `context/` outside the store as `memory: external edit <files>` (`Chassis-Source: external/files`); a secret is refused, not committed; runs before every store write, at start and when the Memory tab lists |
| `AutoPush`, `install`, `schedule_missing`, `start_check`, `start_user_memory_checks` | `memory/autosync.py` | `push = "auto"` (debounced 2 min after a memory commit, failure kept for the sync bar) and the fetch/rebase at server start; `schedule_missing` asks for the push of an added project whose branch the backup does not have (a repaired memory commits nothing) |
| `integrate`, `push`, `note`, `status` | `memory/sync.py` | fetch and rebase when behind with a clean tree (conflict: abort, report the two counts, never force), then push |
| `sync`, `add_rows`, `row` | `memory/index.py` | the `MEMORY.md` table rows (`\| [[stem]] \`path\` \| description \| updated \|`): `MemoryStore.apply` calls `_sync_index` so a write adds the row of a new file, bumps the date of the written one, drops rows of files that are gone, in the same commit; `chassis init` adds the missing context rows to an existing index |
| `CONTEXT_FILES`, `CONTEXT_DIR`, `template` | `memory/context.py` | the five `context/` files of a project (headings only; `design-system.md` is the UI rules file); `chassis init` writes them, the memory store reads and writes `context/…` paths like memory |
| `archive`, `next_number`, `parse_spec` | `memory/specs.py` (+ `commands/spec.py`, tool `spec_archive`) | move a finished spec and its notes to `specs/archive/YYYY-MM/` with an `INDEX.md` line and one commit; the next free `T-NNN` counts the archive |

## Exceptions and models
| Name | Path |
|---|---|
| `SessionError` and subclasses | `sessions/errors.py` |
| `ChannelError`, `ChannelNotFound`, `ChannelConflict` | `channels/errors.py` |
| `RunMeta`, `RunSummary`, `ChassisEvent`, `LEGACY_KINDS` | `runs/schemas.py` |
| `EngineConfig`, `EngineSession`, `SessionCapabilities`, `PermissionRequest` | `engines/base.py` |
| `HarnessFacts` | `engines/probe.py` |
| `Connection`, `ConnectionRequestError` | `connections/connection.py` |

## Top-level modules by design
`app.py`, `server.py`, `cli.py`, `project_router.py` (`/api/project`, `/api/project-settings`, `/api/client-log`), `mcp_http.py`, `window.py`, `appwindow.py`, `buildui.py`, `selfcheck.py`, `appearance.py`.
`launcher.py` and `output.py` live in `commands/`, `project.py` in `core/`.
