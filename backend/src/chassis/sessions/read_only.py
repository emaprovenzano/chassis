"""Read-only shell commands that need no card, only in a Trusted project.

The list is closed on purpose: anything not recognised here asks. In a Restricted project a repo
could make even ``git status`` run a program (``core.fsmonitor``, ``core.pager``), so this rule
applies to Trusted projects only.
"""

from __future__ import annotations

import glob
import os
import re
import shlex
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..acp import fields
from ..engines.guard import acp_resolve_path
from .always_scope import SHELL_META, inside_project


@dataclass(frozen=True)
class Options:
    """The options of one read-only program that need no card; any other one asks.

    None of them writes a file, runs a program, follows links while walking folders or takes a
    path as its value. *short*: letters that may be combined (``-la``) and end in a number
    (``-n5``). *long*: whole names, with or without ``=value``.
    """

    short: str = ""
    long: frozenset[str] = frozenset()


def _long(names: str) -> frozenset[str]:
    return frozenset(f"--{name}" for name in names.split())


#: Programs that only read, with the options they may carry.
PROGRAMS: dict[str, Options] = {
    "ls": Options("aAlhRrtS1dFspinog", _long("all almost-all human-readable recursive color")),
    "pwd": Options("LP"),
    "cat": Options("nbsAeEtTuv", _long("number")),
    "head": Options("ncqv", _long("lines bytes")),
    "tail": Options("ncqv", _long("lines bytes")),
    "wc": Options("lwcmL", _long("lines words bytes chars")),
    "grep": Options(
        "rnilLcvwxEFPohHsqABCme",
        _long(
            "include exclude exclude-dir color line-number ignore-case recursive count"
            " files-with-matches fixed-strings extended-regexp word-regexp invert-match"
            " context after-context before-context max-count no-messages"
        ),
    ),
    "rg": Options(
        "nilcvwxFPoUSsNHIeABCmgtTu",
        _long(
            "files hidden no-ignore glob type type-not line-number ignore-case smart-case count"
            " files-with-matches fixed-strings word-regexp invert-match multiline context"
            " after-context before-context max-count max-depth sort heading no-heading color"
        ),
    ),
    "tree": Options("adfhpsDLIPC", _long("dirsfirst noreport gitignore prune")),
    "stat": Options("cft", _long("format printf")),
    "file": Options("bi", _long("brief mime mime-type")),
    "du": Options("hsacdk", _long("max-depth summarize human-readable exclude")),
}
#: The ``find`` tests and actions that need no card: none writes, runs a program or follows links.
FIND_WORDS = frozenset(
    [
        "-name",
        "-iname",
        "-path",
        "-ipath",
        "-regex",
        "-iregex",
        "-type",
        "-maxdepth",
        "-mindepth",
        "-size",
        "-mtime",
        "-mmin",
        "-newer",
        "-empty",
        "-not",
        "-and",
        "-or",
        "-a",
        "-o",
        "-print",
        "-print0",
        "-prune",
    ]
)
_GIT_DIFF = (
    "stat shortstat numstat name-only name-status summary patch no-patch raw cached staged color"
    " no-color word-diff unified diff-filter ignore-all-space ignore-space-change find-renames"
    " no-renames merge-base check quiet exit-code no-ext-diff no-textconv abbrev"
)
_GIT_LOG = (
    f"{_GIT_DIFF} oneline graph decorate all branches remotes tags abbrev-commit no-merges merges"
    " first-parent reverse follow max-count skip since until after before author grep format"
    " pretty date left-right"
)
#: The ``git`` subcommands that only read, with the options they may carry.
GIT_COMMANDS: dict[str, Options] = {
    "status": Options("sbuvz", _long("short branch porcelain untracked-files ignored show-stash")),
    "diff": Options("pUwbMsaR", _long(_GIT_DIFF)),
    "log": Options("pUwbMsnSGiEF", _long(_GIT_LOG)),
    "show": Options("pUwbMs", _long(_GIT_LOG)),
}
#: ``git branch`` may only list: the flags that do not create, move or delete a branch.
GIT_BRANCH_ALLOWED = frozenset({"-a", "-r", "-v", "-vv", "--list", "--show-current"})
_SHORT_OPTION = re.compile(r"-([A-Za-z1]*?)([0-9]*)")
_FIND_NUMBER = re.compile(r"-[0-9]+[A-Za-z]?")
#: Whole-word redirections a read-only chain may carry; any other ``<`` or ``>`` refuses.
ALLOWED_REDIRECTIONS = re.compile(r"(?<!\S)(?:2>&1|2>/dev/null|>/dev/null|1>/dev/null)(?!\S)")
#: The same tokens beside a chain operator (``2>/dev/null;``), where a word boundary is the
#: operator too.
_ALLOWED_REDIRECTIONS_AT_OPERATOR = re.compile(
    r"(?<![^\s;&|])(?:2>&1|2>/dev/null|>/dev/null|1>/dev/null)(?![^\s;&|])"
)
#: The operators that join read-only segments; any other punctuation asks.
ALLOWED_OPERATORS = frozenset({";", "&&", "||", "|"})
MAX_SEGMENTS = 20
#: Variables the shell or the programs it runs read: assigning one changes what runs.
SPECIAL_VARIABLES = frozenset(
    {
        "PATH",
        "HOME",
        "IFS",
        "CDPATH",
        "ENV",
        "BASH_ENV",
        "PS4",
        "SHELLOPTS",
        "BASHOPTS",
        "GLOBIGNORE",
        "PROMPT_COMMAND",
        "TMPDIR",
        "PWD",
        "OLDPWD",
        "SHELL",
        "PAGER",
        "EDITOR",
        "VISUAL",
        "LANG",
        "TERM",
        "XDG_CONFIG_HOME",
    }
)
SPECIAL_PREFIXES = (
    "GIT_",
    "LD_",
    "DYLD_",
    "BASH_",
    "LESS",
    "LC_",
    "PYTHON",
    "NODE_",
    "OPENCODE",
    "CLAUDE",
    "SSH_",
)
_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=(.*)$")
_VARIABLE_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,31}$")
_WHOLE_VARIABLE = re.compile(r"^\$(?:([A-Za-z_][A-Za-z0-9_]*)|\{([A-Za-z_][A-Za-z0-9_]*)\})$")
_PATH_VARIABLE = re.compile(r"^\$(?:([A-Za-z_][A-Za-z0-9_]*)|\{([A-Za-z_][A-Za-z0-9_]*)\})/(.*)$")


def is_read_only(tool_input: dict[str, Any] | None, cwd: Path, roots: Iterable[Path] = ()) -> bool:
    """Whether this tool input is one of the closed read-only commands, inside cwd or a root."""
    command = fields.command_of(tool_input)
    if command is None or not isinstance(tool_input, dict):
        return False
    roots_tuple = tuple(roots)
    cwd_ok, cwd_value = fields.cwd_of(tool_input)
    if not cwd_ok or not inside_project(cwd_value, cwd, roots_tuple):
        return False
    base = acp_resolve_path(cwd_value, cwd) if isinstance(cwd_value, str) else Path(cwd)
    logical = os.path.normpath(base)  # the shell's own idea of where it is: links kept
    if isinstance(command, str):
        text = ALLOWED_REDIRECTIONS.sub(" ", command)
        text = _ALLOWED_REDIRECTIONS_AT_OPERATOR.sub(" ", text)
        if any(char in text for char in "<>#") or "\n" in text or "\r" in text:
            return False
        split = _split_chain(text)
        if split is None:
            return False
        segments, operators = split
    else:
        segments = [list(command)]
        operators = []

    variables: dict[str, str] = {}
    prefix = True  # only assignments and `cd` so far: they surely ran before what follows
    for index, argv in enumerate(segments):
        words = [_substitute_word(word, variables) for word in argv]
        if not words or any(char in SHELL_META for word in words for char in word):
            return False
        assignment = len(words) == 1 and _ASSIGNMENT.fullmatch(words[0]) is not None
        if assignment or words[0] == "cd":
            # After a command, in a pipe or behind `||` it may not run, and the paths checked
            # from here on would not be the ones the shell opens.
            if not prefix or (index < len(operators) and operators[index] not in {";", "&&"}):
                return False
            if assignment:
                name, value = words[0].split("=", 1)
                if not _harmless_variable(name, value):
                    return False
                variables[name] = value
                continue
            logical = os.path.normpath(os.path.join(logical, words[1])) if len(words) == 2 else ""
            target = _cd_target(words, base, logical)
            if target is None or not inside_project(str(target), cwd, roots_tuple):
                return False
            base = target
            continue
        prefix = False
        piped = index > 0 and operators[index - 1] == "|"
        if words[0] == "echo" and not piped:
            continue
        if piped and words[0] not in PROGRAMS:
            return False
        if not _command_read_only(words, base, cwd, roots_tuple):
            return False
    return True


def _harmless_variable(name: str, value: str) -> bool:
    """Whether this assignment only names a value for the rest of the chain."""
    return not (
        _VARIABLE_NAME.fullmatch(name) is None
        or name.upper() in SPECIAL_VARIABLES
        or name.upper().startswith(SPECIAL_PREFIXES)
        or name in os.environ
        or not value
        or any(char.isspace() for char in value)
        or any(char in "*?[]~" for char in value)
    )


def _cd_target(words: list[str], base: Path, logical: str) -> Path | None:
    """The folder a ``cd`` surely lands in; ``None`` when it may fail or the shell and the file
    system disagree on it: after ``cd link``, ``cd ..`` goes back to the link's own folder
    (*logical*), not to the parent of the folder it names."""
    if len(words) != 2:
        return None
    arg = words[1]
    if not (os.path.isabs(arg) or arg in {".", ".."} or arg.startswith(("./", "../"))):
        return None
    target = Path(os.path.realpath(os.path.join(base, arg)))
    if target != Path(os.path.realpath(logical)):
        return None
    return target if target.is_dir() and os.access(target, os.X_OK) else None


def _split_chain(text: str) -> tuple[list[list[str]], list[str]] | None:
    """The command segments and the operators between them; ``None`` when the chain asks."""
    lexer = shlex.shlex(text, posix=True, punctuation_chars=";&|")
    lexer.whitespace_split = True
    lexer.commenters = ""
    try:
        tokens = list(lexer)
    except ValueError:
        return None
    segments: list[list[str]] = []
    operators: list[str] = []
    current: list[str] = []
    for token in tokens:
        if token and all(char in ";&|" for char in token):
            if token not in ALLOWED_OPERATORS or not current:
                return None
            segments.append(current)
            operators.append(token)
            current = []
        else:
            current.append(token)
    if not current:
        return None
    segments.append(current)
    if len(segments) > MAX_SEGMENTS:
        return None
    return segments, operators


def _substitute_word(word: str, variables: dict[str, str]) -> str:
    """A whole ``$NAME``/``${NAME}``, or ``$NAME/relative``, replaced from *variables*."""
    whole = _WHOLE_VARIABLE.fullmatch(word)
    if whole:
        name = whole.group(1) or whole.group(2) or ""
        return variables.get(name, word)
    path = _PATH_VARIABLE.fullmatch(word)
    if path:
        name = path.group(1) or path.group(2) or ""
        suffix = path.group(3)
        if (
            name in variables
            and not suffix.startswith(("/", "~"))
            and not any(char in SHELL_META for char in suffix)
        ):
            return f"{variables[name]}/{suffix}"
    return word


def _command_read_only(argv: list[str], base: Path, cwd: Path, roots: Iterable[Path]) -> bool:
    """One read-only segment, its relative paths and ``git -C`` resolved from *base*."""
    allowed = (cwd, *roots)
    program, args = argv[0], argv[1:]
    if program == "git":
        return _git_read_only(args, base, allowed)
    if program == "find":
        if any(
            arg.startswith("-") and arg not in FIND_WORDS and not _FIND_NUMBER.fullmatch(arg)
            for arg in args
        ):
            return False
        operands: list[str] | None = [arg for arg in args if not arg.startswith("-")]
    else:
        options = PROGRAMS.get(program)
        operands = None if options is None else _operands(args, options)
    return operands is not None and all(_stays_inside(word, base, allowed) for word in operands)


def _operands(args: list[str], options: Options) -> list[str] | None:
    """The words of *args* that are not options (an option's separate value included: it is
    checked as a path too); ``None`` when an option is not in *options*."""
    operands: list[str] = []
    for index, arg in enumerate(args):
        if arg == "--":
            return operands + args[index + 1 :]
        if not arg.startswith("-") or arg == "-":
            operands.append(arg)
        elif arg.startswith("--"):
            if arg.split("=", 1)[0] not in options.long:
                return None
        else:
            short = _SHORT_OPTION.fullmatch(arg)
            if short is None or any(letter not in options.short for letter in short.group(1)):
                return None
    return operands


def _stays_inside(word: str, base: Path, allowed: tuple[Path, ...]) -> bool:
    """Whether *word*, read as a path from *base*, stays in *allowed* once its links are followed;
    a glob must, for every file it matches now."""
    if any(char in word for char in "*?["):
        # `.*` can match `..`, `**` and `[` differ between shells.
        if word.startswith((".", "/", "~")) or ".." in word or "**" in word or "[" in word:
            return False
        names = glob.glob(word, root_dir=base)
        if any(name.startswith("-") for name in names):
            return False  # the program would read that file name as an option
        return all(inside_project(f"./{name}", base, allowed) for name in names)
    return inside_project(word, base, allowed)


def _git_read_only(args: list[str], base: Path, allowed: tuple[Path, ...]) -> bool:
    rest = list(args)
    while rest and rest[0] in {"-C", "--no-pager"}:
        if rest[0] == "--no-pager":
            rest = rest[1:]
            continue
        if len(rest) < 2 or not inside_project(rest[1], base, allowed):
            return False
        base = acp_resolve_path(rest[1], base)
        rest = rest[2:]
    if not rest or _in_bare_repo(base):
        return False
    subcommand, args = rest[0], rest[1:]
    if subcommand == "branch":
        return all(arg in GIT_BRANCH_ALLOWED for arg in args)
    options = GIT_COMMANDS.get(subcommand)
    operands = None if options is None else _operands(args, options)
    return operands is not None and all(_stays_inside(word, base, allowed) for word in operands)


def _in_bare_repo(base: Path) -> bool:
    """Whether git, run in *base*, may take a plain folder of the project as its repository: a
    cloned repo can hold a bare one, whose ``config`` names programs git runs."""
    folder = Path(os.path.realpath(base))
    for path in (folder, *folder.parents):
        if os.path.lexists(path / "HEAD"):
            return True
        if (path / ".git").exists():
            return False
    return False
