"""Orchestrator write guard."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from chassis.app import create_app
from chassis.core.config import Settings
from chassis.engines.guard import OTHER_PROJECT, OTHER_PROJECT_MESSAGE, acp_denial


def call(tool: str, path: str | None) -> dict[str, object]:
    tool_input = {} if path is None else {"file_path": path}
    return {"tool_name": tool, "tool_input": tool_input, "cwd": "/ws"}


def denied_reason(  # noqa: ANN001, ANN201
    request, protected=(), user_memory=None, other_projects=(), own_roots=()
):
    """The one guard, asked the way an agent's permission request reaches it."""
    denial = acp_denial(
        {"name": request["tool_name"]},
        request["tool_input"],
        cwd=request["cwd"],
        protected=protected,
        user_memory=user_memory,
        other_projects=other_projects,
        own_roots=own_roots,
    )
    return denial.message if denial else None


@pytest.fixture()
def roots(tmp_path: Path) -> list[Path]:
    meta = tmp_path / "ws" / "proj-notes"
    meta.mkdir(parents=True)
    return [meta, tmp_path / "home" / ".claude"]


def test_a_write_inside_the_chassis_folder_is_not_refused(roots: list[Path]) -> None:
    assert denied_reason(call("Write", str(roots[0] / "memory" / "x.md"))) is None
    assert denied_reason(call("Edit", str(roots[1] / "projects" / "m.md"))) is None


@pytest.mark.parametrize("tool", ["Write", "Edit", "MultiEdit", "NotebookEdit"])
def test_a_write_outside_the_chassis_folder_reaches_the_user(tool: str, tmp_path: Path) -> None:
    assert denied_reason(call(tool, str(tmp_path / "ws" / "proj-be" / "app.py"))) is None


def test_traversal_and_relative_paths_are_not_refused(roots: list[Path], tmp_path: Path) -> None:
    sneaky = str(roots[0] / ".." / "proj-be" / "app.py")
    assert denied_reason(call("Write", sneaky)) is None
    relative = {**call("Write", "../proj-be/app.py"), "cwd": str(roots[0])}
    assert denied_reason(relative) is None
    inside = {**call("Write", "memory/x.md"), "cwd": str(roots[0])}
    assert denied_reason(inside) is None


def test_a_symlink_out_of_the_chassis_folder_is_not_refused(
    roots: list[Path], tmp_path: Path
) -> None:
    target = tmp_path / "ws" / "proj-be"
    target.mkdir()
    (roots[0] / "link").symlink_to(target)

    assert denied_reason(call("Write", str(roots[0] / "link" / "a.py"))) is None


def test_other_tools_are_not_guarded() -> None:
    assert denied_reason(call("Bash", None)) is None


def test_write_without_path_is_left_to_the_user() -> None:
    assert denied_reason(call("Write", None)) is None


def test_the_templates_route_is_gone(tmp_path: Path) -> None:
    meta = tmp_path / "proj-notes"
    meta.mkdir()
    (meta / "chassis.toml").write_text(
        'name = "proj"\n\n[project]\nid = "test-guard-01"\n', encoding="utf-8", newline="\n"
    )
    (meta / "prompts" / "templates").mkdir(parents=True)
    (meta / "prompts" / "templates" / "a.md").write_text(
        "---\nname: A\n---\nbody\n", encoding="utf-8", newline="\n"
    )
    settings = Settings(root=tmp_path, port=8768, token="t", meta_dir=meta)
    client = TestClient(
        create_app(settings), headers={"x-chassis-token": "t"}, base_url="http://127.0.0.1:8768"
    )

    response = client.get("/api/templates")

    assert response.status_code == 404


def test_memory_is_denied_to_every_agent_with_the_tool_to_use(roots: list[Path]) -> None:
    protected = [roots[0] / "memory"]
    reason = denied_reason(call("Edit", str(roots[0] / "memory" / "topics" / "x.md")), protected)
    assert reason is not None
    assert "mem_append" in reason
    assert "mem_str_replace" in reason
    sneaky = str(roots[0] / "specs" / ".." / "memory" / "x.md")
    assert denied_reason(call("Write", sneaky), protected) is not None


def test_memory_guard_leaves_other_paths_and_reads_alone(roots: list[Path]) -> None:
    protected = [roots[0] / "memory"]
    meta = roots[0]
    for tool, name in (
        ("Write", "specs/T-1.md"),
        ("Write", "knowledge/a.md"),
        ("Read", "memory/x.md"),
        ("Write", "memory-notes.md"),
    ):
        assert denied_reason(call(tool, str(meta / name)), protected) is None


@pytest.fixture()
def user_memory(tmp_path: Path) -> Path:
    path = tmp_path / "cfg" / "chassis" / "memory"
    path.mkdir(parents=True)
    return path


@pytest.mark.parametrize("tool", ["Write", "Edit", "MultiEdit", "NotebookEdit"])
def test_user_memory_is_denied_to_every_agent(tool: str, user_memory: Path) -> None:
    for target in (user_memory / "profile.md", user_memory / ".." / "memory" / "preferences.md"):
        reason = denied_reason(call(tool, str(target)), (), user_memory)
        assert reason is not None
        assert 'scope="user"' in reason and "mem_append" in reason


def test_only_the_memory_files_are_guarded(user_memory: Path, tmp_path: Path) -> None:
    other = tmp_path / "ws" / "app.py"
    assert denied_reason(call("Write", str(other)), (), user_memory) is None
    link = tmp_path / "ws" / "link"
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(user_memory)
    assert denied_reason(call("Write", str(link / "profile.md")), (), user_memory) is not None


def test_the_instructions_name_the_worktrees_folder(tmp_path: Path) -> None:
    """The agent is told the absolute folder; it never has to guess where the worktrees go."""
    from chassis import instructions
    from chassis.core import discovery

    root = tmp_path / "proj"
    meta = root / ".chassis"
    meta.mkdir(parents=True)
    (meta / "chassis.toml").write_text(
        'name = "proj"\n\n[project]\nid = "test-guard-02"\n', encoding="utf-8", newline="\n"
    )
    folder = str(discovery.state_dir_for(root) / "worktrees")

    assert instructions.builtin(instructions.worktrees_dir(root)).count(folder) == 1
    # without a project the text still reads, with a visible placeholder
    assert "{worktrees}" not in instructions.builtin()


@pytest.mark.parametrize(
    "name",
    [
        "mcp__chassis__mem_read",
        "mcp__chassis__mem_write",
        "mcp__chassis-mem__mem_read",
        "chassis_mem_read",
        "chassis_mem_append",
        "chassis-mem_mem_read",
    ],
)
def test_chassis_tools_are_never_file_writes(name: str) -> None:
    frame = {"name": name, "kind": "other"}
    assert acp_denial(frame, {"path": "context/architecture.md"}, cwd="/ws") is None
    assert acp_denial(frame, {"file_path": "/etc/x"}, cwd="/ws") is None


def test_live_frame_and_foreign_path_tools_reach_the_user(tmp_path: Path) -> None:
    outside = str(tmp_path / "code" / "a.py")
    other = {"name": "mcp__other__thing", "kind": "other"}
    assert acp_denial(other, {"path": outside}, cwd="/ws") is None
    write = {"name": "Write", "kind": "edit"}
    assert acp_denial(write, {"file_path": outside}, cwd="/ws") is None


def test_a_denial_carries_the_code_and_the_path_for_the_ui(
    roots: list[Path], user_memory: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.setenv("HOME", str(elsewhere))
    monkeypatch.setenv("USERPROFILE", str(elsewhere))
    project = tmp_path / "ws"
    meta = roots[0]  # <tmp>/ws/proj-notes: inside the project

    def denial(path: Path, *, protected=(), user=None):  # noqa: ANN001, ANN202
        return acp_denial(
            {"name": "Write"},
            {"file_path": str(path)},
            cwd=project,
            protected=protected,
            user_memory=user,
        )

    memory = denial(meta / "memory" / "x.md", protected=[meta / "memory"])
    assert memory is not None
    assert (memory.code, memory.path) == ("memory_files", "proj-notes/memory/x.md")

    user = denial(user_memory / "profile.md", user=user_memory)
    assert user is not None and user.code == "user_memory"
    assert user.path == str(user_memory.resolve() / "profile.md")


def test_the_builtin_instructions_explain_a_refused_write() -> None:
    from chassis import instructions

    # ACP carries no reason in the deny answer: the rule is stated up front instead.
    text = instructions.builtin()
    assert "A refused write" in text
    assert "write guard" in text


def test_a_write_in_another_project_is_refused(tmp_path: Path) -> None:
    project = tmp_path / "project"
    other = tmp_path / "other"
    project.mkdir()
    other.mkdir()
    target = other / "app.py"

    denial = acp_denial(
        {"name": "Write"},
        {"file_path": str(target)},
        cwd=project,
        other_projects=[other],
    )

    assert denial is not None
    assert denial.code == OTHER_PROJECT
    assert denial.message == OTHER_PROJECT_MESSAGE
    assert "another chassis project" in denial.message


def test_this_project_its_worktrees_and_a_nested_project_are_allowed(tmp_path: Path) -> None:
    outer = tmp_path / "outer"
    nested = outer / "nested"
    worktrees = outer / "worktrees"
    for folder in (nested, worktrees):
        folder.mkdir(parents=True)

    assert (
        acp_denial(
            {"name": "Write"},
            {"file_path": str(nested / "app.py")},
            cwd=nested,
            other_projects=[outer],
        )
        is None
    )
    assert (
        acp_denial(
            {"name": "Write"},
            {"file_path": str(worktrees / "app.py")},
            cwd=nested,
            other_projects=[outer],
            own_roots=(worktrees,),
        )
        is None
    )


def test_a_symlink_and_a_traversal_into_another_project_are_refused(tmp_path: Path) -> None:
    project = tmp_path / "project"
    other = tmp_path / "other"
    project.mkdir()
    other.mkdir()
    (other / "app.py").write_text("x = 1\n", encoding="utf-8")
    (project / "link").symlink_to(other)

    for target in (project / "link" / "app.py", project / ".." / "other" / "app.py"):
        denial = acp_denial(
            {"name": "Write"},
            {"file_path": str(target)},
            cwd=project,
            other_projects=[other],
        )
        assert denial is not None
        assert denial.code == OTHER_PROJECT
