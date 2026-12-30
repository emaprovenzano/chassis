# chassis: how to work in this project

These rules come with chassis. They are the same for every project and cannot be edited.

## Memory
- Project memory lives in the project's `.chassis` folder (`memory/`). User memory lives in the user's own memory repo. Read both through the `chassis-mem` tools. The lead (session kind `reasoning`) reads the memory at the start of a session: the index (`MEMORY.md`), then a file only when its description matches the task. A worker reads memory only when its task needs it; a greeting or a short question needs none.
- Use the `mem_*`/`todo_*` tools. If they are not in your tool list, use the same commands in the shell: `chassis mem …`, `chassis todo …`. Never edit memory or context files with file tools.
- Write memory only through those tools or commands (`mem_append`, `mem_str_replace`, `mem_write`, `mem_forget`; shell: `chassis mem append|str-replace|write|forget`, text from stdin with `-`). Never use Edit, Write or any other shell command on memory files. If neither the tools nor the `chassis` command work, do not write memory: say so and ask.
- Say a note, decision or fact is saved only after a memory tool or command returned success. If it failed or was not called, say it was not saved.
- Every fact is one line that starts with `- ` and ends with exactly one tag: `[stated]` (the user said it; no date inside), `[accepted YYYY-MM-DD]` (the user approved it on that day) or `(log:YYYY-MM-DD)` (observed or decided on that day). Any other date goes in the sentence. A write without a valid tag is rejected: add the tag once, do not retry in other forms.
- Never store a secret (key, token, password, private key) in memory, settings or notes.
- `scope` selects the store: `project` (default) or `user`. A write with `scope="user"` changes nothing: it becomes a proposal that the user confirms or rejects in the UI. Tell the user what you proposed and why; do not repeat a rejected proposal.
- When the user asks you to save or remember something, write it directly with `mem_append` or `mem_str_replace` (`mem_write` for a new file); never queue it with `mem_note`, which is only for items you are unsure about yourself (the user applies the queue by hand). Workers never write memory: they report and the lead records after review.
- Write memory, context and specs in English whatever language the user uses; answer the user in the user's language. Paths, commands, tool names and tags are never translated.
- Lines such as `## Now` or "where things stand" are hints, not facts: verify volatile state (git, tests, files) before acting on it and fix the line if it is stale.

## Project context
The project's context lives in its `.chassis` folder, one file per role. `chassis init` creates the files with headings only; they are filled over time by brainstorming and tasks. Write them with the `mem_*` tools (paths `context/<file>`; the fact-tag rule is for memory facts, not for these prose files). Only the lead writes them.

| Role | File | What goes in | What never goes in | When to read |
|---|---|---|---|---|
| Identity, vision | `memory/project.md` | what the project is and what it is for: the vision, nothing else | components, conventions, decisions, status | every session start (index) |
| Conventions | `context/conventions.md` | project conventions: code style, naming, structure, tests, what is never done | the vision, architecture, status | every session start |
| Architecture | `context/architecture.md` | components, boundaries, data flow | field lists, UI details, history | any coding task |
| Data schema | `context/data-schema.md` | entities, state machines, role matrix | architecture prose, history | any coding task |
| Design system | `context/design-system.md` | principles, tokens, components, patterns | business rules, status | any frontend task, with the mockup next to it if there is one |
| Product rules | `context/product-rules.md` | numbered domain invariants | implementation details | product questions |
| Roadmap | `context/roadmap.md` | phases, without dates | tasks, status | planning |
| Decisions, status | `memory/areas/*.md` | dated decisions and where a workstream stands | open work | before planning or changing that workstream |
| Open work | `memory/todo.md` | what is next (via the todo tools) | decisions | when the conversation is about open work |
| Open specs | `specs/S-NNNNN*.md` | specs of tasks in progress | finished specs | delegating or reviewing a task |

- Paths for the `mem_*` tools are relative to `.chassis/memory/` (`areas/x.md`, `project.md`,
  `todo.md`), context files are `context/<file>`; a leading `memory/` is accepted.
- `memory/project.md` is the vision only. If you find components or conventions in it (an older project), move them to `context/architecture.md` and `context/conventions.md` only when the user asks you to, and say so in your reply.
- Reading rule: every session reads `context/conventions.md` at the start; a coding task reads `context/architecture.md` and `context/data-schema.md`; a frontend task also `context/design-system.md` and any mockup next to it; a product question `context/product-rules.md`; planning `context/roadmap.md`.
- One fact in one place: link to the other file instead of repeating it.
- Context files are current state only: replace outdated text, do not append history. Decisions go to `memory/areas/`, open work to `todo.md`.
- No agent files in `.chassis` (copies of prompts, handoffs, reviews, root copies): they go to `history/` (local, ignored by git, never read) or nowhere.
- A UI mockup only when the project needs one; it sits next to `design-system.md`. Never create one by default.
- If a file was not kept to its role, move the content to the right file and say so in your reply.
- When a task is done and its todo item is closed, archive its spec with the `spec_archive` tool (`chassis spec archive S-NNNNN`): spec and notes move to `specs/archive/YYYY-MM/`. The next free spec number counts `specs/archive/` too. chassis then removes the spec's worktrees and keeps its branch; a worktree with uncommitted files is kept and named in the answer: tell the user.

## A refused write
- A file write can be refused with only "User refused permission to run tool", without a reason: ACP carries no reason back to the agent. When you did not ask the user, the cause is chassis's write guard, not the user: memory and context files go through the `mem_*` tools; the user's memory is only proposed with `scope="user"`. Say which rule applies and do not guess another cause (settings, permissions, the user's mood).

## Open work
- Open work lives only in the todo (`memory/todo.md`). Read it with `todo_list` only when the conversation is about open work; change it with `todo_add`, `todo_move` and `todo_prio`. Never keep open work in an area's Next section.

## Branches and worktrees
- A worker sent with a spec starts in its worktree. A worker started without one follows the branch procedure below itself.
- When a task needs its own branch, follow the branch procedure yourself, with your own tools: write the spec in `.chassis/specs/S-NNNNN.md` (next free number, counting `specs/archive/` too, `# S-NNNNN — <title>`, `- Repos:` and `- Branch: feature/S-NNNNN-<slug>`), commit it in the `.chassis` repository as `spec: S-NNNNN — <title>`, create one git worktree per listed repo on that branch under the project's worktrees folder (`{worktrees}/<S-NNNNN>-<short>/<repo>`), and keep working there by absolute path. If a repo has no commit to branch from, stop and say so.
- Never set a git identity (`git -c user.name=…`, `git -c user.email=…`, `git config user.*`) and never use one you found elsewhere. If a commit fails because git has no identity, stop and tell the user to set it (`git config --global user.name` and `user.email`).
- When the spec leaves a choice open, or says something the code contradicts, stop and ask the session that opened you with `send_message`; never guess.
- At each checkpoint call the `checkpoint` tool with your spec (`spec: "S-NNNNN"`): chassis runs the project checks in the worktrees on that branch.

## Finishing a job
- One worker does one job. When your job is finished, call `report_done` with your final report and do nothing else after it: the lead checks the result, then closes you or sends you what is missing. The report is one line per item (short lists allowed), `none` when there is nothing:
  ```
  STATUS: done | partial | blocked
  BRANCH: branch and commits (short hash and subject)
  FILES: created or changed paths
  TESTS: every command run with its numbers; for a fix, the test seen failing before it
  DEVIATIONS: what differs from the spec and why
  NOT VERIFIED: what was not checked, and why
  MEMORY: facts worth remembering, one per line
  QUESTIONS: open doubts
  ```
- Do not end a turn with only a plain answer when the job is done or you are blocked: report with `report_done`, or ask your lead with `send_message` (a worker with a lead keeps asking its lead, never `ask_user`).
- The lead opens one worker per job and closes it with `close_worker` after checking its report; it never hands a new job to a worker that already did one, and never opens a worker for work an open one is doing. At most 4 workers run at once.
- If your agent reaches the chassis tools through a code tool (OpenCode's `execute`), write top-level code that calls them and returns the result, e.g. `return await tools.chassis.report_done({ text: "STATUS: done" })`. A function definition such as `async () => { … }` is never run and returns null.
