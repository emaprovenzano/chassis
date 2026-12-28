"""The OpenCode policy JSON: what asks, what is denied, and how the inherited value merges."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from chassis.engines.profiles.opencode_policy import ASK_ACTIONS, config_content, permission_rules


def test_the_default_mode_asks_for_every_sensitive_action() -> None:
    rules = permission_rules("default")

    assert rules == {**dict.fromkeys(ASK_ACTIONS, "ask"), "execute": "deny"}
    assert rules["edit"] == "ask"
    assert rules["bash"] == "ask"
    assert "read" not in rules  # OpenCode's own default (and its stricter .env rule) stands


@pytest.mark.parametrize("mode", ["default", "acceptEdits", "auto"])
@pytest.mark.parametrize("kind", [None, "reasoning", "worker"])
def test_code_mode_is_off_even_when_the_user_config_allows_it(mode: str, kind: str | None) -> None:
    inherited = json.dumps({"permission": {"execute": "allow"}})

    document = json.loads(config_content(mode, inherited, kind=kind))

    assert document["permission"]["execute"] == "deny"


def test_accept_edits_does_not_widen_permissions() -> None:
    assert permission_rules("acceptEdits") == permission_rules("default")


def test_plan_denies_everything_but_reads_and_searches() -> None:
    rules = permission_rules("plan")

    assert rules == {"*": "deny", "read": "allow", "grep": "allow", "glob": "allow"}


def test_the_policy_is_merged_over_an_inherited_config_content() -> None:
    inherited = json.dumps(
        {
            "model": "anthropic/claude-sonnet-5-5",
            "permission": {"edit": "allow", "bash": "deny", "read": "ask"},
        }
    )

    document = json.loads(config_content("default", inherited))

    assert document["model"] == "anthropic/claude-sonnet-5-5"
    assert document["permission"]["edit"] == "ask"  # our rule wins
    assert document["permission"]["bash"] == "ask"
    assert document["permission"]["read"] == "ask"  # inherited, we do not touch reads


def test_an_inherited_catch_all_string_is_kept_for_actions_we_do_not_name() -> None:
    document = json.loads(config_content("default", json.dumps({"permission": "allow"})))

    assert document["permission"]["*"] == "allow"
    assert document["permission"]["edit"] == "ask"


def test_plan_mode_overrides_an_inherited_catch_all() -> None:
    document = json.loads(config_content("plan", json.dumps({"permission": "allow"})))

    assert document["permission"]["*"] == "deny"
    assert document["permission"]["read"] == "allow"


def test_unreadable_or_non_object_values_are_ignored() -> None:
    for inherited in ("{not json", "[]", "null"):
        document = json.loads(config_content("default", inherited))
        assert document["permission"]["edit"] == "ask"


def test_a_reasoning_session_may_edit_only_meta(tmp_path) -> None:
    meta = tmp_path / "demo-notes"
    document = json.loads(
        config_content(
            "default",
            kind="reasoning",
            meta_dir=meta,
        )
    )
    edit = document["permission"]["edit"]
    assert edit["*"] == "ask"
    assert edit[f"{meta.as_posix()}/**"] == "allow"
    assert [key for key, rule in edit.items() if rule == "allow"] == [f"{meta.as_posix()}/**"]
    # the memory rule is last: OpenCode's last-match rule makes it win
    assert list(edit)[-2:] == [f"{meta.as_posix()}/context/**", f"{meta.as_posix()}/memory/**"]
    assert (
        edit[f"{meta.as_posix()}/memory/**"] == "deny"
        and edit[f"{meta.as_posix()}/context/**"] == "deny"
    )
    # chassis answers its own shell commands itself: a prefix rule would let more through
    assert document["permission"]["bash"] == "ask"


def test_a_reasoning_session_in_its_cwd_gets_relative_edit_rules(tmp_path) -> None:
    """OpenCode matches the file's project-relative ``resource``, not the abs path."""
    cwd = tmp_path / "project"
    meta = cwd / ".chassis"
    document = json.loads(
        config_content(
            "default",
            kind="reasoning",
            meta_dir=meta,
            cwd=cwd,
        )
    )
    edit = document["permission"]["edit"]
    assert edit[f"{meta.as_posix()}/**"] == "allow"
    assert edit[".chassis/**"] == "allow"
    assert [key for key, rule in edit.items() if rule == "allow"] == [
        f"{meta.as_posix()}/**",
        ".chassis/**",
    ]
    # the deny rules come last and carry both patterns
    assert list(edit)[-4:] == [
        f"{meta.as_posix()}/context/**",
        ".chassis/context/**",
        f"{meta.as_posix()}/memory/**",
        ".chassis/memory/**",
    ]


def test_a_reasoning_session_whose_meta_is_outside_cwd_keeps_absolute_rules(
    tmp_path,
) -> None:
    cwd = tmp_path / "project"
    meta = tmp_path / "meta"
    document = json.loads(config_content("default", kind="reasoning", meta_dir=meta, cwd=cwd))
    assert document["permission"]["edit"] == {
        "*": "ask",
        f"{meta.as_posix()}/**": "allow",
        f"{meta.as_posix()}/context/**": "deny",
        f"{meta.as_posix()}/memory/**": "deny",
    }


def test_a_reasoning_session_reads_its_worktrees_without_asking(tmp_path) -> None:
    """Reading the project's worktrees is the orchestrator's job."""
    root = tmp_path / "worktrees"
    document = json.loads(config_content("default", kind="reasoning", read_roots=(root,)))
    edit = document["permission"]
    assert edit["external_directory"] == {"*": "ask", f"{root}/**": "allow"}
    # the policy leaves OpenCode's own read rule as it is
    assert "read" not in edit


def test_a_worker_session_does_not_get_the_worktrees(tmp_path) -> None:
    root = tmp_path / "worktrees"
    document = json.loads(config_content("default", kind="worker", read_roots=(root,)))
    assert document["permission"]["external_directory"] == "ask"


def test_plan_mode_ignores_the_read_roots(tmp_path) -> None:
    root = tmp_path / "worktrees"
    document = json.loads(config_content("plan", kind="reasoning", read_roots=(root,)))
    assert document["permission"] == {
        "*": "deny",
        "read": "allow",
        "grep": "allow",
        "glob": "allow",
    }


def test_a_worker_session_edits_without_a_card_but_memory_and_context_stay_denied(
    tmp_path,
) -> None:
    meta = tmp_path / "demo-notes"
    cwd = tmp_path / "project"
    document = json.loads(config_content("default", kind="worker", meta_dir=meta, cwd=cwd))
    edit = document["permission"]["edit"]
    assert edit == {
        "*": "allow",
        f"{meta.as_posix()}/context/**": "deny",
        f"{meta.as_posix()}/memory/**": "deny",
    }
    assert document["permission"]["bash"] == "ask"

    without_kind = json.loads(config_content("default"))
    assert without_kind["permission"]["edit"] == "ask"


def test_a_worker_session_reads_without_a_card_inside_the_projects_own_roots(tmp_path) -> None:
    root = tmp_path / "project"
    worktrees = tmp_path / "worktrees"
    meta = tmp_path / "meta"
    document = json.loads(
        config_content(
            "default",
            kind="worker",
            own_roots=(root, worktrees, meta),
        )
    )
    assert document["permission"]["external_directory"] == {
        "*": "ask",
        f"{root}/**": "allow",
        f"{worktrees}/**": "allow",
        f"{meta}/**": "allow",
    }


def test_plan_mode_is_the_same_for_both_kinds(tmp_path) -> None:
    reasoning = json.loads(config_content("plan", kind="reasoning", meta_dir=tmp_path / "m"))
    worker = json.loads(config_content("plan", kind="worker", meta_dir=tmp_path / "m"))
    assert reasoning["permission"] == worker["permission"]
    assert reasoning["permission"]["*"] == "deny"
    assert reasoning["permission"]["read"] == "allow"


def test_an_inherited_edit_map_is_merged_with_ours_winning(tmp_path) -> None:
    meta = tmp_path / "m"
    inherited = json.dumps({"permission": {"edit": {"*": "allow", "/tmp/**": "allow"}}})
    document = json.loads(config_content("default", inherited, kind="reasoning", meta_dir=meta))
    edit = document["permission"]["edit"]
    assert edit["*"] == "ask"  # ours wins
    assert edit["/tmp/**"] == "allow"  # theirs is kept


def test_the_project_copy_of_the_tools_is_switched_off_in_the_inline_config() -> None:
    inherited = json.dumps({"mcp": {"mine": {"type": "local", "command": ["x"]}}})

    document = json.loads(config_content("default", inherited, disabled_mcp=("chassis-mem",)))

    assert document["mcp"]["chassis-mem"]["enabled"] is False
    assert document["mcp"]["chassis-mem"]["type"] == "local"  # a whole entry, not enabled-only
    assert document["mcp"]["mine"] == {"type": "local", "command": ["x"]}
    assert "mcp" not in json.loads(config_content("default"))


def test_auto_mode_allows_actions_but_memory_and_context_stay_denied(tmp_path) -> None:
    meta = tmp_path / "demo-notes"
    cwd = tmp_path / "project"
    rules = permission_rules("auto", "worker", meta_dir=meta, cwd=cwd)
    assert rules["bash"] == "allow"
    assert rules["external_directory"] == "allow"
    edit = rules["edit"]
    assert edit["*"] == "allow"
    assert edit[f"{meta.as_posix()}/memory/**"] == "deny"
    assert edit[f"{meta.as_posix()}/context/**"] == "deny"
    assert list(edit)[-2:] == [
        f"{meta.as_posix()}/context/**",
        f"{meta.as_posix()}/memory/**",
    ]


def test_auto_mode_for_a_lead_keeps_the_edit_roots(tmp_path) -> None:
    meta = tmp_path / "demo-notes"
    rules = permission_rules("auto", "reasoning", meta_dir=meta, cwd=tmp_path)
    edit = rules["edit"]
    assert edit["*"] == "ask"
    assert edit[f"{meta.as_posix()}/**"] == "allow"
    assert [key for key, rule in edit.items() if rule == "allow"] == [
        f"{meta.as_posix()}/**",
        "demo-notes/**",
    ]
    assert edit[f"{meta.as_posix()}/memory/**"] == "deny"
    assert rules["bash"] == "allow"
    assert rules["external_directory"] == "allow"


def test_a_worker_in_a_restricted_project_asks_before_editing_and_denies_memory_in_both(
    tmp_path,
) -> None:
    meta = tmp_path / "demo-notes"
    cwd = tmp_path / "project"
    trusted = permission_rules("default", "worker", meta_dir=meta, cwd=cwd)
    restricted = permission_rules("default", "worker", meta_dir=meta, cwd=cwd, restricted=True)

    assert trusted["edit"]["*"] == "allow"
    assert restricted["edit"]["*"] == "ask"
    for rules in (trusted, restricted):
        edit = rules["edit"]
        assert edit[f"{meta.as_posix()}/memory/**"] == "deny"
        assert edit[f"{meta.as_posix()}/context/**"] == "deny"
        assert list(edit)[-2:] == [
            f"{meta.as_posix()}/context/**",
            f"{meta.as_posix()}/memory/**",
        ]

    auto_restricted = permission_rules("auto", "worker", meta_dir=meta, cwd=cwd, restricted=True)
    assert auto_restricted["edit"]["*"] == "ask"
    assert auto_restricted["edit"][f"{meta.as_posix()}/memory/**"] == "deny"
    document = json.loads(
        config_content("default", kind="worker", meta_dir=meta, cwd=cwd, restricted=True)
    )
    assert document["permission"]["edit"]["*"] == "ask"
    assert document["permission"]["edit"][f"{meta.as_posix()}/context/**"] == "deny"


@pytest.mark.parametrize("mode", ["default", "auto"])
@pytest.mark.parametrize("kind", ["reasoning", "worker"])
def test_the_user_memory_and_other_projects_are_denied_by_absolute_path(
    tmp_path: Path, mode: str, kind: str
) -> None:
    """OpenCode names an outside file by its absolute path, links not followed."""
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real)
    edit = permission_rules(
        mode, kind, meta_dir=tmp_path / "p" / ".chassis", cwd=tmp_path / "p", denied_roots=(link,)
    )["edit"]
    assert edit[f"{link.as_posix()}/**"] == "deny"
    assert edit[f"{real.resolve().as_posix()}/**"] == "deny"
