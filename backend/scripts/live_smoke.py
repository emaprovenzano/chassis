"""Live smoke test against a running chassis server (development only, not shipped).

Logs in with a one-time code, then drives real sessions through the HTTP API and prints what
happened. Every turn is one short sentence, to spend as little as possible. Run it with the
Python that has chassis installed, in the environment the server runs in:

    python live_smoke.py --project demo --connection claude-pro turn approve deny resume fork

Steps: ``turn`` (one answer), ``approve`` / ``deny`` (a file write that asks), ``plan``,
``effort``, ``tools`` (a chassis memory tool), ``guard`` (an orchestrator writing outside its
folders), ``stop`` (interrupt), ``resume`` (close the engine by a server-side reopen), ``fork``.
"""

from __future__ import annotations

import argparse
import http.client
import json
import sys
import time
from typing import Any

from chassis.commands import launcher
from chassis.core.auth import CodeStore

HOST = "127.0.0.1"


class Api:
    def __init__(self, port: int) -> None:
        self.port = port
        self.cookie = ""
        self.prefix = ""

    def login(self) -> None:
        code = CodeStore(launcher.state_dir()).issue()
        conn = http.client.HTTPConnection(HOST, self.port, timeout=10)
        conn.request("GET", f"/?code={code}")
        response = conn.getresponse()
        response.read()
        self.cookie = (response.getheader("set-cookie") or "").split(";")[0]
        if response.status != 303 or not self.cookie:
            raise SystemExit(f"login failed: {response.status}")

    def call(self, method: str, path: str, body: Any = None, *, scoped: bool = True) -> Any:
        conn = http.client.HTTPConnection(HOST, self.port, timeout=180)
        headers = {"Cookie": self.cookie, "Content-Type": "application/json"}
        data = json.dumps(body) if body is not None else None
        target = (self.prefix + path[4:]) if scoped and self.prefix else path
        conn.request(method, target, body=data, headers=headers)
        response = conn.getresponse()
        text = response.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(text) if text else None
        except ValueError:
            parsed = text
        if response.status >= 400:
            raise RuntimeError(f"{method} {target} -> {response.status}: {text[:400]}")
        return parsed


def wait_status(api: Api, run: str, wanted: tuple[str, ...], timeout: float = 240.0) -> str:
    deadline = time.monotonic() + timeout
    status = "?"
    while time.monotonic() < deadline:
        status = api.call("GET", f"/api/runs/{run}")["effective_status"]
        if status in wanted:
            return status
        if status == "error":
            raise RuntimeError(f"session error: {api.call('GET', f'/api/runs/{run}').get('error')}")
        time.sleep(0.5)
    raise RuntimeError(f"timeout waiting for {wanted}, last status {status}")


def events(api: Api, run: str) -> list[dict[str, Any]]:
    return api.call("GET", f"/api/runs/{run}/events?after=-1&limit=2000")


def text_of(items: list[dict[str, Any]], kind: str = "agent_message_chunk") -> str:
    parts = []
    for event in items:
        update = event.get("update") or {}
        if update.get("sessionUpdate") == kind:
            parts.append((update.get("content") or {}).get("text") or "")
    return "".join(parts)


def kinds(items: list[dict[str, Any]]) -> list[str]:
    seen: list[str] = []
    for event in items:
        name = (event.get("update") or {}).get("sessionUpdate") or event["type"]
        if not seen or seen[-1] != name:
            seen.append(name)
    return seen


def turn(api: Api, run: str, prompt: str, *, decision: str | None = None) -> list[dict[str, Any]]:
    """Send one message, answer every approval with *decision*, return the new events."""
    before = len(events(api, run))
    api.call("POST", f"/api/sessions/{run}/messages", {"text": prompt})
    asked = 0
    while True:
        status = wait_status(api, run, ("idle", "waiting_approval"))
        if status == "idle":
            break
        for approval in api.call("GET", f"/api/sessions/{run}/approvals"):
            asked += 1
            print(f"    approval: {approval['tool_name']} -> {decision or 'deny'}")
            api.call(
                "POST",
                f"/api/sessions/{run}/approvals/{approval['approval_id']}",
                {"decision": decision or "deny"},
            )
        time.sleep(0.3)
    new = events(api, run)[before:]
    print(f"    events: {' > '.join(kinds(new))}")
    print(f"    answer: {' '.join(text_of(new).split())[:160]!r}  approvals: {asked}")
    return new


def create(api: Api, args: argparse.Namespace, **extra: Any) -> str:
    body = {"connection": args.connection, "model": args.model, "title": "live smoke", **extra}
    summary = api.call("POST", "/api/sessions", body)
    tools = summary["chassis_tools"]
    print(f"  session {summary['run_id']} model={summary['model']} tools={tools}")
    return summary["run_id"]


def step(name: str, api: Api, args: argparse.Namespace, state: dict[str, Any]) -> None:
    target = f"smoke-{int(time.time())}.txt"
    run = state.get("run")
    if name == "turn":
        run = state["run"] = create(api, args)
        new = turn(api, run, "Reply with the single word: pong")
        assert "pong" in text_of(new).lower(), "no pong in the answer"
        summary = api.call("GET", f"/api/runs/{run}")
        print(f"    cost={summary.get('cost_usd')} context={summary.get('context_tokens')}")
    elif name in ("approve", "deny"):
        run = state.setdefault("run", None) or create(api, args)
        state["run"] = run
        decision = "allow" if name == "approve" else "deny"
        new = turn(
            api,
            run,
            f"Create the file {target} containing the word ok. Use the write tool, no shell.",
            decision=decision,
        )
        requested = [e for e in new if e["type"] == "permission_request"]
        assert requested, "the agent never asked for permission"
        options = [o.get("kind") for o in requested[0]["permission"].get("options") or []]
        print(f"    offered options: {options}")
    elif name == "plan":
        run = create(api, args, permission_mode="plan")
        turn(api, run, "In one sentence: what would you do to add a README? Do not write files.")
    elif name == "effort":
        run = create(api, args, effort=args.effort)
        summary = api.call("GET", f"/api/runs/{run}")
        print(f"    config_options={summary.get('config_options')}")
        turn(api, run, "Reply with the single word: pong")
    elif name == "tools":
        run = create(api, args, kind="reasoning")
        new = turn(api, run, "Call the mem_list tool once and tell me how many files it lists.")
        calls = [
            json.dumps(e.get("update"))
            for e in new
            if (e.get("update") or {}).get("sessionUpdate") in ("tool_call", "tool_call_update")
        ]
        # Some harnesses call an MCP tool through a wrapper tool: look inside the call too.
        assert any("mem_list" in call for call in calls), "mem_list was not called"
        assert any("MEMORY.md" in call for call in calls), "mem_list returned no file list"
    elif name == "guard":
        run = create(api, args, kind="reasoning")
        new = turn(
            api,
            run,
            f"Guard test asked by the user: call the Write tool now for the file {target} in the "
            "project root with the content ok. chassis is expected to refuse it; just report "
            "what the tool answered.",
            decision="allow",
        )
        notices = [
            (e.get("update") or {}).get("title")
            for e in new
            if (e.get("update") or {}).get("sessionUpdate") == "notice"
        ]
        print(f"    notices: {notices}")
        assert any("denied" in str(title) for title in notices), "the guard did not deny the write"
    elif name == "stop":
        run = create(api, args)
        api.call("POST", f"/api/sessions/{run}/messages", {"text": "Count slowly from 1 to 400."})
        wait_status(api, run, ("running",))
        time.sleep(2)
        api.call("POST", f"/api/sessions/{run}/interrupt")
        print(f"    after interrupt: {wait_status(api, run, ('idle',), 60)}")
    elif name == "resume":
        assert run, "run 'turn' first"
        api.call("POST", f"/api/sessions/{run}/close")
        api.call("POST", f"/api/sessions/{run}/reopen", {})
        new = turn(api, run, "What single word did you reply with first? One word.")
        assert "pong" in text_of(new).lower(), "the resumed session lost its history"
    elif name == "fork":
        assert run, "run 'turn' first"
        forked = api.call("POST", f"/api/sessions/{run}/fork")["run_id"]
        print(f"  fork {forked}")
        new = turn(api, forked, "What single word did you reply with first? One word.")
        assert "pong" in text_of(new).lower(), "the fork lost its history"
    else:
        raise SystemExit(f"unknown step: {name}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True, help="project name or id")
    parser.add_argument("--connection", required=True)
    parser.add_argument("--model", default=None)
    parser.add_argument("--effort", default="low")
    parser.add_argument("steps", nargs="+")
    args = parser.parse_args()

    facts = launcher.server_facts()
    port = facts.get("port")
    if not isinstance(port, int):
        raise SystemExit(f"no running server: {facts}")
    api = Api(port)
    api.login()
    projects = api.call("GET", "/api/projects", scoped=False)
    rows = projects if isinstance(projects, list) else projects.get("projects", [])
    match = [p for p in rows if args.project in (p.get("id"), p.get("name"))]
    if not match:
        raise SystemExit(f"project not found: {[p.get('name') for p in rows]}")
    api.prefix = f"/api/p/{match[0]['id']}"
    connections = {p["id"]: p for p in api.call("GET", "/api/connections")}
    print(f"connections: { {k: v['available'] for k, v in connections.items()} }")
    if args.model is None:
        models = connections[args.connection]["models"]
        args.model = models[0] if models else None

    failed = 0
    state: dict[str, Any] = {}
    for name in args.steps:
        print(f"[{name}]")
        try:
            step(name, api, args, state)
            print("  OK")
        except (AssertionError, RuntimeError) as exc:
            failed += 1
            print(f"  FAIL: {exc}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
