"""A login error of the agent becomes one readable line."""

from __future__ import annotations

from chassis.engines.auth_errors import login_expired_line


def test_an_expired_claude_login_names_the_provider_and_the_command() -> None:
    line = login_expired_line("claude-code", "OAuth session expired and could not be refreshed")
    assert line == "Claude Code login expired: run claude auth login"
    assert login_expired_line("claude-code", "Invalid authentication credentials (401)")
    assert login_expired_line("codex", "Not logged in") == "Codex login expired: run codex login"


def test_other_errors_and_unknown_agents_are_left_alone() -> None:
    assert login_expired_line("claude-code", "You have hit your usage limit") is None
    assert login_expired_line("claude-code", None) is None
    assert login_expired_line("nobody", "OAuth session expired") is None
