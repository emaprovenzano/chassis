"""How any agent's tool call is shown in chassis.

ACP leaves the meaning of a call to each adapter: Claude names the tool in
``_meta.claudeCode.toolName``, Codex titles a call ``spawnAgent`` or ``wait``, OpenCode answers a
``subagent`` call with a child session. This module folds all of them into one view::

    {"type": "subagent" | "command" | "read" | "edit" | "search" | "fetch" | "think" | "other",
     "label": str, "summary": str, "parent_id": str | None}

:class:`ToolViews` follows one run and remembers what a later update no longer repeats (the tool
of a call, the child sessions of a subagent); :func:`tool_view` is the same view for a single line,
which is what an old log without the view stored gets.
"""

from __future__ import annotations

import json
from typing import Any

from ..acp import fields

TITLE_MAX_CHARS = 80
SUMMARY_MAX_CHARS = 120
PLAN_STATUSES = frozenset({"pending", "in_progress", "completed"})
#: Claude's own names, which the ACP ``kind`` alone would call ``think``.
CLAUDE_SUBAGENT_NAMES = frozenset({"agent", "task"})
#: Codex's two subagent calls (start, results) and their kind.
CODEX_SUBAGENT_TITLES = frozenset({"spawnagent", "wait"})
OPENCODE_SUBAGENT_TITLE = "subagent"
#: The ACP kind, mapped to the chassis type.
KIND_TYPES = {
    "execute": "command",
    "read": "read",
    "edit": "edit",
    "search": "search",
    "fetch": "fetch",
    "think": "think",
}
#: The input fields a summary may quote, per type, most useful first.
TYPE_FIELDS = {
    "command": ("command", "CommandLine", "cmd", "description", "prompt"),
    "read": ("file_path", "path", "description"),
    "edit": ("file_path", "path", "description"),
    "search": ("pattern", "query", "path", "description"),
    "fetch": ("url", "query", "description"),
    "subagent": ("description", "agent", "prompt"),
    "think": ("description", "prompt"),
    "other": (
        "description",
        "prompt",
        "text",
        "command",
        "CommandLine",
        "cmd",
        "file_path",
        "path",
        "query",
    ),
}
#: The default order, for any type not in :data:`TYPE_FIELDS`.
SUMMARY_FIELDS = (
    "description",
    "prompt",
    "text",
    "command",
    "CommandLine",
    "cmd",
    "file_path",
    "path",
    "query",
    "pattern",
    "url",
)
#: Codex's automatic approval of a call: not a row of its own.
REVIEW_APPROVED = "approved"
REVIEW_DENIED = "denied"


def tool_kind(name: str | None) -> str:
    lowered = (name or "").lower()
    if lowered in {"read", "notebookread"}:
        return "read"
    if lowered in {"edit", "multiedit", "write", "notebookedit"}:
        return "edit"
    if lowered in {"bash", "bashoutput"}:
        return "execute"
    if lowered in {"grep", "glob", "ls"}:
        return "search"
    if lowered in {"webfetch", "websearch"}:
        return "fetch"
    return "other"


def tool_title(name: str | None, tool_input: Any) -> str:
    path = input_path(tool_input)
    lowered = (name or "").lower()
    if lowered in {"read", "notebookread"}:
        return f"Read {path}" if path else "Read"
    if lowered in {"edit", "multiedit", "notebookedit"}:
        return f"Edit {path}" if path else "Edit"
    if lowered == "write":
        return f"Write {path}" if path else "Write"
    if lowered in {"bash", "bashoutput"}:
        command = tool_input.get("command") if isinstance(tool_input, dict) else None
        if isinstance(command, str) and command.strip():
            return f"Run: {one_line(command)[:TITLE_MAX_CHARS]}"
        return "Run"
    return name or "Tool"


class ToolViews:
    """The view of every tool call of one run, advanced by its log lines in order."""

    def __init__(self) -> None:
        self._views: dict[str, dict[str, Any]] = {}
        #: Child session or thread id -> the subagent call it belongs to (OpenCode, Codex).
        self._child_owner: dict[str, str] = {}

    def annotate(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        """The view of one ACP line, or ``None`` when the line is not a tool call."""
        update = payload.get("update")
        if payload.get("type") != "update" or not isinstance(update, dict):
            return None
        if update.get("sessionUpdate") not in ("tool_call", "tool_call_update"):
            return None
        tool_id = update.get("toolCallId")
        if not isinstance(tool_id, str) or not tool_id:
            return None
        view = build_view(update, previous=self._views.get(tool_id))
        view["parent_id"] = view["parent_id"] or self._owner_of(update)
        self._views[tool_id] = view
        self._remember_children(update, tool_id)
        return view

    def _owner_of(self, update: dict[str, Any]) -> str | None:
        """The subagent call a nested call belongs to, as the adapters state it."""
        claude = _claude_meta(update)
        parent = claude.get("parentToolUseId")
        if isinstance(parent, str) and parent:
            return parent
        child = _opencode_child(update)
        return self._child_owner.get(child) if child else None

    def _remember_children(self, update: dict[str, Any], tool_id: str) -> None:
        """OpenCode and Codex name the child *after* the call: keep the link for its calls."""
        child = _opencode_child_start(update)
        if child:
            self._child_owner[child] = tool_id
            return
        raw_input = update.get("rawInput")
        if not isinstance(raw_input, dict):
            return
        threads = raw_input.get("receiverThreadIds")
        if isinstance(threads, list):
            for thread in threads:
                if isinstance(thread, str) and thread:
                    self._child_owner[thread] = tool_id


def tool_view(update: dict[str, Any]) -> dict[str, Any] | None:
    """The view of one tool call on its own, for a line stored without one."""
    if not isinstance(update, dict):
        return None
    if update.get("sessionUpdate") not in ("tool_call", "tool_call_update"):
        return None
    return build_view(update, previous=None)


def build_view(update: dict[str, Any], previous: dict[str, Any] | None) -> dict[str, Any]:
    """The view of one ``tool_call`` or ``tool_call_update``, going on from *previous*."""
    raw_input = update.get("rawInput")
    raw_input = raw_input if isinstance(raw_input, dict) else {}
    raw_output = update.get("rawOutput")
    raw_output = raw_output if isinstance(raw_output, dict) else {}
    title = _text(update.get("title"))
    name = _text(update.get("name"))
    tool_name = _claude_tool_name(update) or name
    kind = _text(update.get("kind"))
    parent = _claude_meta(update).get("parentToolUseId")
    parent_id = parent if isinstance(parent, str) and parent else None

    guardian = _guardian_target(update)
    if guardian is not None:
        # Codex's automatic approval: it is the state of the call it reviews, not a row.
        return {
            "type": "other",
            "label": "",
            "summary": "",
            "parent_id": parent_id,
            "hidden": True,
            "review_target": guardian,
            "review_status": _guardian_status(update),
        }
    mcp = fields.wrapped_mcp_call(tool_name, raw_input) or fields.codex_mcp_call(update)
    if mcp is None and not name and not title:
        server = raw_input.get("server")
        tool = raw_input.get("tool")
        if (
            isinstance(server, str)
            and server
            and isinstance(tool, str)
            and tool
            and (previous or {}).get("label") == f"{server} · {tool}"
        ):
            arguments = raw_input.get("arguments")
            mcp = (server, tool, arguments if isinstance(arguments, dict) else {})
    if mcp is not None:
        server, tool, arguments = mcp
        return {
            "type": "other",
            "label": f"{server} · {tool}",
            "summary": _summary_of("other", arguments, previous, 2),
            "parent_id": parent_id,
        }

    told = _type_of(title, tool_name, kind, raw_output)
    previous_type = _text((previous or {}).get("type")) or None
    view_type = told or previous_type or "other"
    label = _label_of(view_type, title, tool_name, raw_input, previous)
    summary = _summary_of(view_type, raw_input, previous, 2 if view_type == "other" else 1)

    return {
        "type": view_type,
        "label": label,
        "summary": summary,
        "parent_id": parent_id,
    }


def _type_of(
    title: str, tool_name: str | None, kind: str, raw_output: dict[str, Any]
) -> str | None:
    """The type this line states, or ``None`` when it says nothing about it."""
    lowered = tool_name.lower() if tool_name else ""
    title_lowered = title.lower()
    if lowered in CLAUDE_SUBAGENT_NAMES or title_lowered in CODEX_SUBAGENT_TITLES:
        return "subagent"
    if title_lowered == OPENCODE_SUBAGENT_TITLE:
        return "subagent"
    if lowered:
        via_name = KIND_TYPES.get(tool_kind(tool_name))
        if via_name:
            return via_name
        # A tool name chassis does not know (an OpenCode ``shell``, a Codex ``exec``): its kind
        # still says what it does when the adapter sent one.
        if kind in KIND_TYPES:
            return KIND_TYPES[kind]
        return "other"
    if kind in KIND_TYPES:
        return KIND_TYPES[kind]
    if _opencode_child_running(raw_output):
        return "subagent"
    return None


def _label_of(
    view_type: str,
    title: str,
    tool_name: str | None,
    raw_input: dict[str, Any],
    previous: dict[str, Any] | None,
) -> str:
    if view_type == "subagent":
        agent = _text(raw_input.get("agent")) or _text(raw_input.get("subagent_type"))
        if agent:
            return agent
    if tool_name:
        return tool_name
    if previous is not None and previous.get("type") == view_type and previous.get("label"):
        return _text(previous.get("label"))
    if title:
        return title
    return _default_label(view_type)


def _default_label(view_type: str) -> str:
    return {
        "subagent": "Subagent",
        "command": "Command",
        "read": "Read",
        "edit": "Edit",
        "search": "Search",
        "fetch": "Fetch",
        "think": "Thinking",
    }.get(view_type, "Tool")


def _summary_of(
    view_type: str,
    raw_input: dict[str, Any],
    previous: dict[str, Any] | None,
    limit: int,
) -> str:
    """One or two input fields as ``key: value``: the fields a person reads first."""
    parts: list[str] = []
    for key in TYPE_FIELDS.get(view_type, SUMMARY_FIELDS):
        value = raw_input.get(key)
        if isinstance(value, str) and value.strip():
            parts.append(f"{key}: {one_line(value)}")
            if len(parts) >= limit:
                break
    if parts:
        return " · ".join(parts)[:SUMMARY_MAX_CHARS]
    if previous is not None and previous.get("summary"):
        return _text(previous.get("summary"))
    # Nothing worth a line: the label already names the call (never its JSON).
    return ""


#: How Codex's adapter starts the id of a "Guardian Review" call.
GUARDIAN_CALL = "guardian_assessment:"


def _guardian_target(update: dict[str, Any]) -> str | None:
    """The call a Codex "Guardian Review" assesses: its review and target ids.

    The first line carries them in ``rawInput``, the answer in ``rawOutput``. Both are the model's
    words in any other call, so only the call id counts: Codex's adapter makes it.
    """
    if not _text(update.get("toolCallId")).startswith(GUARDIAN_CALL):
        return None
    for holder in (update.get("rawInput"), update.get("rawOutput")):
        if not isinstance(holder, dict):
            continue
        review = _text(holder.get("reviewId"))
        target = _text(holder.get("targetItemId"))
        if review and target:
            return target
    return None


def _guardian_status(update: dict[str, Any]) -> str:
    """What the review decided; ``approved`` or ``denied``, empty while it runs."""
    for holder in (update.get("rawOutput"), update.get("rawInput")):
        review = holder.get("review") if isinstance(holder, dict) else None
        word = _text(review.get("status")).lower() if isinstance(review, dict) else ""
        if word == REVIEW_APPROVED:
            return REVIEW_APPROVED
        if word in ("denied", "rejected"):
            return REVIEW_DENIED
    return ""


def _claude_meta(update: dict[str, Any]) -> dict[str, Any]:
    meta = update.get("_meta")
    if not isinstance(meta, dict):
        return {}
    claude = meta.get("claudeCode")
    return claude if isinstance(claude, dict) else {}


def _claude_tool_name(update: dict[str, Any]) -> str | None:
    name = _claude_meta(update).get("toolName")
    return name if isinstance(name, str) and name else None


def _opencode_child(update: dict[str, Any]) -> str | None:
    meta = update.get("_meta")
    if not isinstance(meta, dict):
        return None
    child = meta.get("opencode/child-session")
    return _text(child.get("id")) if isinstance(child, dict) else None


def _opencode_child_start(update: dict[str, Any]) -> str | None:
    """The session id an OpenCode ``subagent`` call opens, once it answered."""
    raw_output = update.get("rawOutput")
    if not isinstance(raw_output, dict):
        return None
    metadata = raw_output.get("metadata")
    if not isinstance(metadata, dict):
        return None
    return _text(metadata.get("sessionID")) or None


def _opencode_child_running(raw_output: dict[str, Any]) -> bool:
    metadata = raw_output.get("metadata")
    return isinstance(metadata, dict) and metadata.get("status") == "running"


def tool_locations(tool_input: Any) -> list[dict[str, Any]] | None:
    path = input_path(tool_input)
    return [{"path": path}] if path else None


def tool_content(name: str | None, tool_input: Any) -> list[dict[str, Any]] | None:
    if not isinstance(tool_input, dict):
        return None
    lowered = (name or "").lower()
    path = input_path(tool_input)
    if lowered == "edit":
        old = as_text(tool_input.get("old_string")) or ""
        new = as_text(tool_input.get("new_string")) or ""
        return [diff_block(path, old, new)] if path and (old or new) else None
    if lowered == "multiedit":
        edits = tool_input.get("edits")
        if not isinstance(edits, list):
            return None
        parts: list[dict[str, Any]] = []
        for edit in edits:
            if not isinstance(edit, dict):
                continue
            old = as_text(edit.get("old_string")) or ""
            new = as_text(edit.get("new_string")) or ""
            edit_path = input_path(edit) or path
            if edit_path and (old or new):
                parts.append(diff_block(edit_path, old, new))
        return parts or None
    if lowered == "write":
        new = as_text(tool_input.get("content")) or ""
        return [diff_block(path, None, new)] if path else None
    return None


def diff_block(path: str, old: str | None, new: str) -> dict[str, Any]:
    return {"type": "diff", "path": path, "oldText": old, "newText": new}


def plan_entries(tool_input: Any) -> list[dict[str, Any]]:
    todos = tool_input.get("todos") if isinstance(tool_input, dict) else None
    if not isinstance(todos, list):
        return []
    entries: list[dict[str, Any]] = []
    for todo in todos:
        if not isinstance(todo, dict):
            continue
        content = as_text(todo.get("content")) or as_text(todo.get("activeForm")) or ""
        if not content:
            continue
        status = todo.get("status")
        entries.append(
            {
                "content": content,
                "priority": "medium",
                "status": status if status in PLAN_STATUSES else "pending",
            }
        )
    return entries


def content_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                if item.get("type") == "text":
                    parts.append(as_text(item.get("text")) or "")
                elif item.get("type") == "image":
                    parts.append("[image]")
        return "\n".join(part for part in parts if part)
    if isinstance(content, dict):
        return json.dumps(content, ensure_ascii=False)
    return "" if content is None else str(content)


def input_path(tool_input: Any) -> str | None:
    if not isinstance(tool_input, dict):
        return None
    for key in ("file_path", "path", "notebook_path"):
        value = tool_input.get(key)
        if isinstance(value, str) and value:
            return value
    return None


def one_line(value: str) -> str:
    return " ".join(value.split())


def as_text(value: Any) -> str | None:
    return value if isinstance(value, str) else None


def _text(value: Any) -> str:
    return value if isinstance(value, str) else ""
