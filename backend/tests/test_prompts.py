"""Built-in prompts, shipped in the package."""

from __future__ import annotations

from chassis import prompts


def test_every_built_in_prompt_is_packaged() -> None:
    for name in ("orchestrator", "extractor", "gather-classify", "gather-convert"):
        assert prompts.load(name).strip()
    # Only the orchestrator prompt carries front matter; the others start with a heading.
    assert prompts.load("orchestrator").startswith("---")


def test_the_orchestrator_prompt_knows_kinds_not_roles() -> None:
    """Specs are written by the reasoning session; workers only implement; no docs role."""
    text = prompts.load("orchestrator")
    assert "docs" not in text
    assert "`code`" not in text
    assert "- Repos:" in text
    assert ".chassis/specs/S-NNNNN.md" in text
    assert "feature/S-NNNNN-<slug>" in text
    assert "fix/S-NNNNN-<slug>" in text
    assert "Workers only implement" in text
    # The delegating session is told what a complete spec is.
    assert "shares none of your context" in text
    assert "<meta>" not in text


def test_the_orchestrator_reads_the_memory_and_a_worker_only_when_needed() -> None:
    """The rule is in the orchestrator prompt, not in every project's AGENTS.md."""
    text = prompts.load("orchestrator")

    assert "At the start of every session read the memory" in text
    assert "Workers do not" in text


def test_the_orchestrator_gives_its_own_subagents_the_read_only_work() -> None:
    """The agent's own subagents take the read-only work."""
    text = prompts.load("orchestrator")
    bullets = [line for line in text.splitlines() if line.startswith("- ")]

    bullet = next(line for line in bullets if "read-only" in line and "subagents" in line)
    assert "Implementation still goes to a chassis worker through `send_message`" in bullet


def test_the_orchestrator_prompt_has_no_claim_marks() -> None:
    text = prompts.load("orchestrator")
    assert "[A]" not in text and "[B]" not in text


def test_no_built_in_prompt_names_a_safe_exit_that_does_not_exist() -> None:
    assert "safe-exit" not in prompts.load("orchestrator")


def test_the_orchestrator_prompt_names_the_other_projects_rules() -> None:
    text = prompts.load("orchestrator")
    assert "Other projects" in text
    assert "`list_project_leads`" in text
    assert '`to: {"project": …, "session": …}`' in text
    assert "Never change anything in another project" in text
    assert "Do not send secrets, keys, tokens or personal data to another project." in text
    assert text.index("Other projects") > text.index("Workers")


def test_the_orchestrator_prompt_names_its_conversation_with_set_title() -> None:
    text = prompts.load("orchestrator")
    assert "`set_title`" in text
    assert "If it answers `kept`, the user chose the name: leave it." in text
    assert (
        "`spec` makes chassis start the worker in the spec's worktree and name it after the spec; "
        "without a spec give `title`"
    ) in " ".join(text.split())


def test_the_orchestrator_prompt_names_spec_in_new() -> None:
    text = " ".join(prompts.load("orchestrator").split())
    assert '{"kind": "worker", "spec": "S-NNNNN", "connection": …, "model": …, "effort": …}' in text
    assert "Before `send_message`, write and commit the spec and create its worktrees" in text
    assert "your message names the spec and does not repeat absolute paths" in text


def test_the_orchestrator_prompt_reads_a_worktree_with_git_dash_c() -> None:
    text = " ".join(prompts.load("orchestrator").split())
    assert (
        "Read a worktree with `git -C <worktree> …` (`status`, `log`, `diff`, `show`, `branch`) "
        "and the plain readers (`ls`, `cat`, `head`, `tail`, `grep`, `find`). These run without "
        "asking, also chained with `;`, `&&`, `||` or `|`, with a `cd` to an absolute path or "
        "`./…` inside the project or a worktree, and with a short variable such as "
        "`W=<worktree>` (no spaces in its value). Anything else asks the user."
    ) in text


def test_the_orchestrator_prompt_says_idle_workers_close() -> None:
    assert "closed by chassis" in prompts.load("orchestrator")


def test_the_orchestrator_prompt_says_archiving_removes_worktrees() -> None:
    text = " ".join(prompts.load("orchestrator").split())
    assert (
        "When the user has merged the work, or dropped it, archive the spec: its worktrees "
        "take disk space until then."
    ) in text


def test_the_orchestrator_prompt_reads_deviations_and_not_verified_before_accepting() -> None:
    text = " ".join(prompts.load("orchestrator").split())
    assert (
        "Read DEVIATIONS and NOT VERIFIED first, and check what matters yourself or ask the "
        "worker, before accepting."
    ) in text
