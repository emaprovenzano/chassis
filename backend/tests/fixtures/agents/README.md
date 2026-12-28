# Tool-call lines of the three agents

Real ACP lines, copied from real runs on the `petclinic` sample project:

| File | Run log | What it holds |
|---|---|---|
| `claude-subagents.jsonl` | a real run | two `Agent` calls, their nested `Bash` calls and the completions |
| `codex-subagents.jsonl` | a real run | two `spawnAgent` calls and two `wait` calls with their `agentsStates` |
| `opencode-subagents.jsonl` | a real run | two `subagent` calls with a child session, and one call the child made |
| `codex-mcp.jsonl` | a real run | one MCP call (`chassis · mem_read`), its Guardian Review and the two answers |

Every string longer than 300 characters is cut and ends with `…` (the prompts and tool
outputs); nothing else is changed. No secret is in these lines.
