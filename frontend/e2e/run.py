#!/usr/bin/env python3
"""Synthetic project state for the e2e suite (never the real one).

    python e2e/run.py <project-dir> <run-id> --status idle [--live] [--awaiting] [--seq 7]
                      [--role code --parent <orchestrator-run-id>]
    python e2e/run.py <project-dir> <run-id> --remove

A run is a ``.meta.json`` plus a ``.jsonl`` where the server reads them (the project's state
dir, ``--runs-dir`` prints it), so the UI shows it without an agent or a provider.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from chassis.core.discovery import state_dir_for


def runs_dir(project: Path) -> Path:
    """Where the server reads the runs of this project (state follows the project id)."""
    return state_dir_for(project.resolve()) / "runs"


def append_turn(log: Path) -> None:
    """One more turn in the log: the UI sees a new (unread) turn end."""
    with log.open("a", encoding="utf-8") as handle:
        handle.write(
            json.dumps(
                {
                    "type": "assistant",
                    "message": {
                        "role": "assistant",
                        "content": [{"type": "text", "text": "Another turn is done."}],
                    },
                }
            )
            + "\n"
        )
        handle.write(json.dumps({"type": "result", "total_cost_usd": 0.2, "num_turns": 3}) + "\n")


def write(project: Path, run_id: str, args: argparse.Namespace) -> None:
    runs = runs_dir(project)
    runs.mkdir(parents=True, exist_ok=True)
    started = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(time.time() - 60))
    meta = {
        "run_id": run_id,
        "task": args.task or run_id,
        "kind": "session",
        # The sidebar lists orchestrators: a session with the reasoning role is one (the server
        # derives the tier from these two fields, so a synthetic run must say the same).
        "role": args.role,
        "provider": "claude-pro",
        "model": "sonnet",
        "cwd": str(project),
        "status": args.status,
        "started_at": started,
        "ended_at": None if args.status in ("running", "idle", "waiting_approval") else started,
        "awaiting_reply": args.awaiting,
        # "live" is what the UI calls an *open* session. A run written while the server is
        # running is never restored, so the flag survives; --live is the session that ended its
        # turn and waits for the user, the default is the closed/restored one.
        "live": args.live,
        # The server restores every unfinished session at start; without an SDK id it would
        # rewrite the run as an error ("cannot resume"). Any id keeps the state we wrote.
        "sdk_session_id": f"e2e-{run_id}",
        "pid": None,
        "tmux": None,
        "parent": args.parent,
    }
    (runs / f"{run_id}.meta.json").write_text(json.dumps(meta), encoding="utf-8")
    log = runs / f"{run_id}.jsonl"
    if not log.exists():
        lines = [
            {"type": "system", "subtype": "init", "session_id": run_id},
            {
                "type": "assistant",
                "message": {"role": "assistant", "content": [{"type": "text", "text": "Working on it."}]},
            },
            {
                "type": "result",
                "total_cost_usd": 0.12,
                "num_turns": args.seq,
                "usage": {"input_tokens": 1200, "output_tokens": 300},
            },
        ]
        if args.status in ("done", "error"):
            lines.append({"type": "result", "subtype": args.status, "total_cost_usd": 0.12})
        log.write_text("\n".join(json.dumps(line) for line in lines) + "\n", encoding="utf-8")
    if args.append_turn:
        append_turn(log)


def remove(project: Path, run_id: str) -> None:
    runs = runs_dir(project)
    for suffix in (".meta.json", ".jsonl", ".prompt", ".sh", ".mcp.json"):
        (runs / f"{run_id}{suffix}").unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("project", type=Path)
    parser.add_argument("run_id")
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--status", default="running")
    parser.add_argument("--task", default="")
    parser.add_argument("--awaiting", action="store_true")
    parser.add_argument("--seq", type=int, default=2)
    parser.add_argument("--role", default="reasoning")
    parser.add_argument("--parent", default=None)
    parser.add_argument("--append-turn", action="store_true", dest="append_turn")
    parser.add_argument("--remove", action="store_true")
    parser.add_argument("--runs-dir", action="store_true", dest="print_runs_dir")
    args = parser.parse_args()
    if args.print_runs_dir:
        print(runs_dir(args.project))
        return
    if args.remove:
        remove(args.project, args.run_id)
        return
    write(args.project, args.run_id, args)


if __name__ == "__main__":
    main()
