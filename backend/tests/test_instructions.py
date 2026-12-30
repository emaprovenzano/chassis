"""The built-in instructions: the role map, the update rules and English storage."""

from __future__ import annotations

from importlib import resources

from chassis import instructions
from chassis.memory.context import CONTEXT_FILES
from chassis.memory.startblock import TOOLS_RULE


def test_the_instructions_hold_the_role_map_and_the_update_rules() -> None:
    text = instructions.builtin()
    assert "## Project context" in text
    for name in CONTEXT_FILES:
        assert f"`context/{name}`" in text
    for rule in ("One fact in one place", "current state only", "No agent files in `.chassis`"):
        assert rule in text
    assert "`context/architecture.md` and `context/data-schema.md`" in text
    assert "`context/design-system.md`" in text and "spec_archive" in text
    assert (
        "chassis then removes the spec's worktrees and keeps its branch; a worktree with "
        "uncommitted files is kept and named in the answer: tell the user."
    ) in text


def test_memory_is_written_in_english_whatever_the_user_language() -> None:
    text = instructions.builtin()
    assert "Write memory, context and specs in English whatever language" in text
    assert "answer the user in the user's language" in text
    assert "Write memory in the user's language" not in text


def test_there_is_only_the_english_text() -> None:
    folder = resources.files("chassis") / "instructions"
    names = {p.name for p in folder.iterdir() if p.name not in {"__init__.py", "__pycache__"}}
    assert names == {"en.md"}


def test_the_instructions_say_tools_first_then_the_shell_commands() -> None:
    text = instructions.builtin()
    assert TOOLS_RULE in text  # the same sentence as the context block and the CLAUDE.md block
    assert "do not write memory: say so and ask" in text  # only when neither way works
    assert "Never use Edit, Write or a shell command on memory files" not in text


def test_an_explicit_request_to_save_is_written_not_queued() -> None:
    from chassis import prompts

    rule = (
        "When the user asks you to save or remember something, write it directly with `mem_append`"
    )
    assert rule in instructions.builtin()
    assert rule in prompts.load("orchestrator")


REPORT_FIELDS = [
    "STATUS",
    "BRANCH",
    "FILES",
    "TESTS",
    "DEVIATIONS",
    "NOT VERIFIED",
    "MEMORY",
    "QUESTIONS",
]


def _report_fields(text: str) -> list[str]:
    import re

    pattern = re.compile(r"^\s*(" + "|".join(REPORT_FIELDS) + r"):", re.MULTILINE)
    return pattern.findall(text)


def test_the_report_template_matches_between_the_instructions_and_the_tool() -> None:
    import asyncio

    from chassis.tools.registry import ToolContext
    from chassis.tools.server import build_server

    ctx = ToolContext(session_id="W-1", kind="worker", channels=object())
    server = build_server(lambda: ctx, name="test")
    tools = asyncio.run(server.list_tools())
    description = next(tool.description for tool in tools if tool.name == "report_done") or ""

    assert _report_fields(instructions.builtin()) == REPORT_FIELDS
    assert _report_fields(description) == _report_fields(instructions.builtin())
    assert "do nothing else after it" in instructions.builtin()
