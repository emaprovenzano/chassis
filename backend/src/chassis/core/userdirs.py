"""User-level chassis directories and ``config.toml``.

On Linux: ``~/.config/chassis/`` holds ``config.toml``, ``connections.toml`` and the user memory;
per-instance runtime files live in ``~/.local/state/chassis/``. ``XDG_CONFIG_HOME`` and
``XDG_STATE_HOME`` move them on every system. Without them, macOS uses the same folders as
Linux (``Library/Application Support`` has a space that breaks ``@`` imports and permission
rules); Windows uses its own folders (``platformdirs``), with the state in a ``state`` subfolder
because the platform has one folder for both.
"""

from __future__ import annotations

import base64
import contextlib
import getpass
import os
import shutil
import sys
import tomllib
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, cast

from . import projectconf, tomlfile

APP_DIR = "chassis"
CONFIG_FILE = "config.toml"
CONNECTIONS_FILE = "connections.toml"
#: Set by the test fixtures (and only by them): the suite must never reach the user's real files,
#: and :func:`check_test_isolation` enforces it.
TEST_ROOT_ENV = "CHASSIS_TEST_ROOT"
CLAUDE_CONFIG_DIR_ENV = "CLAUDE_CONFIG_DIR"


def _default(kind: str) -> Path:
    """The chassis folder of ``kind`` (``config``, ``state``, ``data``) without an XDG variable."""
    if sys.platform == "win32":  # platformdirs has no XDG handling there
        from platformdirs import user_config_path, user_data_path, user_state_path

        if kind == "config":
            return user_config_path(APP_DIR, appauthor=False)
        if kind == "data":
            return user_data_path(APP_DIR, appauthor=False)
        return user_state_path(APP_DIR, appauthor=False) / "state"
    sub = {"config": Path(".config"), "data": Path(".local") / "share"}.get(
        kind, Path(".local") / "state"
    )
    return Path.home() / sub / APP_DIR


def _xdg(var: str, kind: str) -> Path:
    value = os.environ.get(var, "")
    if value.strip() and Path(value).is_absolute():
        return Path(value).expanduser() / APP_DIR
    return _default(kind)


def config_dir() -> Path:
    return _xdg("XDG_CONFIG_HOME", "config")


def state_dir() -> Path:
    return _xdg("XDG_STATE_HOME", "state")


def data_dir() -> Path:
    """Files chassis downloads once and keeps (the ACP adapters), not state or settings."""
    return _xdg("XDG_DATA_HOME", "data")


def private_dir(path: Path) -> Path:
    """*path*, created when missing, that only this user can open (POSIX; Windows profile folders
    already are). One made by an older chassis is closed too."""
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    if os.name == "posix":
        with contextlib.suppress(OSError):  # a file system without permissions
            path.chmod(0o700)
    return path


def neutral_dir() -> Path:
    """A folder of chassis's own to run helper commands in, never a project folder."""
    path = state_dir() / "probe"
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    return path


def chassis_dirs() -> tuple[Path, ...]:
    """The folders chassis keeps its own files in: config, state and data."""
    return config_dir(), state_dir(), data_dir()


def claude_dir(config_dir: str | None = None) -> Path:
    """Where Claude Code keeps its settings and transcripts: the connection's ``config_dir``, else
    ``CLAUDE_CONFIG_DIR``, else ``~/.claude``."""
    chosen = config_dir or os.environ.get(CLAUDE_CONFIG_DIR_ENV)
    return Path(chosen).expanduser() if chosen else Path.home() / ".claude"


def connections_file() -> Path:
    """The user's connections, inside the config dir (so ``XDG_CONFIG_HOME`` moves it)."""
    return config_dir() / CONNECTIONS_FILE


def real_locations() -> dict[str, Path]:
    """Where the user's real files live, whatever the environment says (for the guard)."""
    return {
        "config dir": _default("config"),
        "state dir": _default("state"),
    }


class TestIsolationError(RuntimeError):
    """A test (or the e2e server) is about to use one of the user's real files."""


def app_settings_paths(app_settings: Any) -> dict[str, Path]:
    """The paths of an ``AppSettings`` (or of a ``Settings.app``) the guard must see."""
    paths: dict[str, Path] = {
        "config dir": app_settings.config_dir,
        "state dir": app_settings.state_dir,
    }
    connections = getattr(app_settings, "connections_file", None)
    if connections is not None:
        paths["connections file"] = connections
    return paths


def check_test_isolation(paths: dict[str, Path]) -> None:
    """Refuse to go on when a test is pointed at the user's real config or state folder.

    Only active under ``CHASSIS_TEST_ROOT`` (set by the pytest fixtures and by the e2e server), so
    a normal ``chassis`` run is unaffected.
    """
    if not os.environ.get(TEST_ROOT_ENV, "").strip():
        return
    real = {name: value.resolve() for name, value in real_locations().items()}
    for name, path in paths.items():
        target = Path(path).expanduser()
        try:
            target = target.resolve()
        except OSError:  # pragma: no cover - a path we cannot resolve cannot be checked
            continue
        for real_name, real_path in real.items():
            if target == real_path or real_path in target.parents:
                raise TestIsolationError(
                    f"{name} {target} is inside the user's real {real_name}; "
                    f"set {TEST_ROOT_ENV} paths to a temp dir"
                )


def load_user_config(path: Path | None = None) -> dict[str, Any]:
    """The parsed ``config.toml``; empty when missing or malformed."""
    try:
        data = tomllib.loads((path or config_dir() / CONFIG_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _section_str(config: dict[str, Any], section: str, key: str) -> str | None:
    table = config.get(section)
    value = table.get(key) if isinstance(table, dict) else None
    return value.strip() if isinstance(value, str) and value.strip() else None


def onboarded(config: dict[str, Any] | None = None, connections: int = 0) -> bool:
    """Whether the first-run onboarding is over. ``[user] onboarded`` says it when present (the
    onboarding writes ``false`` at its first step, so a reload does not skip it); an install
    without the key that has a user name and at least one connection counts as over (current
    users never see it)."""
    data = load_user_config() if config is None else config
    table = data.get("user")
    if isinstance(table, dict) and isinstance(table.get("onboarded"), bool):
        return bool(table["onboarded"])
    return _section_str(data, "user", "name") is not None and connections > 0


def user_name(config: dict[str, Any] | None = None) -> str:
    """``user.name`` from ``config.toml``, else the OS user name."""
    configured = _section_str(load_user_config() if config is None else config, "user", "name")
    if configured:
        return configured
    try:
        return getpass.getuser()
    except (KeyError, OSError):
        return "there"


def statusline_file(config: dict[str, Any] | None = None) -> Path | None:
    """``usage.statusline_file`` from ``config.toml``, if set."""
    value = _section_str(
        load_user_config() if config is None else config, "usage", "statusline_file"
    )
    return Path(value).expanduser() if value else None


DEFAULT_PORT = 8765


def projects_file() -> Path:
    return config_dir() / "projects.toml"


#: What the user picks: the names in the help and in ``config.toml``.
LOG_LEVELS: tuple[str, ...] = ("quiet", "info", "verbose")
#: The names the log module knows, one per user choice.
INTERNAL_LOG_LEVELS: dict[str, str] = {"quiet": "warning", "info": "info", "verbose": "ai_supp"}
#: Every value ever stored, including the old names, mapped to today's choice.
_STORED_LEVELS: dict[str, str] = {
    "quiet": "quiet",
    "warning": "quiet",
    "info": "info",
    "verbose": "verbose",
    "debug": "verbose",
    "ai_supp": "verbose",
}


def log_level_choice(value: Any) -> str | None:
    """The user-facing name of a stored value, old names included; ``None`` when unknown."""
    return _STORED_LEVELS.get(value) if isinstance(value, str) else None


def server_log_level(config: dict[str, Any] | None = None) -> str:
    """``server.log_level`` from ``config.toml``, as the log module names it (``info`` default)."""
    table = (load_user_config() if config is None else config).get("server")
    value = table.get("log_level") if isinstance(table, dict) else None
    choice = log_level_choice(value) or "info"
    return INTERNAL_LOG_LEVELS[choice]


def server_port(config: dict[str, Any] | None = None) -> int:
    """``server.port`` from ``config.toml``, else :data:`DEFAULT_PORT`."""
    table = (load_user_config() if config is None else config).get("server")
    value = table.get("port") if isinstance(table, dict) else None
    valid = isinstance(value, int) and not isinstance(value, bool) and value > 0
    return cast(int, value) if valid else DEFAULT_PORT


#: The canonical host of the UI: ``*.localhost`` is loopback by definition (RFC 6761), and a cookie
#: set on it is not sent to any other app on ``127.0.0.1``.
UI_HOST = "chassis.localhost"
IP_HOST = "127.0.0.1"


def ui_host(config: dict[str, Any] | None = None) -> str:
    """The host of every UI URL: ``chassis.localhost``, or ``127.0.0.1`` with ``server.ip_urls``.

    ``ip_urls = true`` in ``config.toml`` is for a webview or browser that cannot resolve
    ``*.localhost``; the session cookie is then shared with every app on ``127.0.0.1``.
    """
    table = (load_user_config() if config is None else config).get("server")
    flag = table.get("ip_urls") if isinstance(table, dict) else None
    return IP_HOST if flag is True else UI_HOST


def user_memory_dir() -> Path:
    """The user's own memory repo: ``~/.config/chassis/memory/``."""
    return config_dir() / "memory"


#: The UI languages (and of the agent's answers); what is stored is English whatever they are.
UI_LANGUAGES = ("en", "it")


def configured_language(config: dict[str, Any] | None = None) -> str | None:
    """``[user] language`` (``[ui] language`` of the first M4 builds as a fallback), if set."""
    data = load_user_config() if config is None else config
    for section in ("user", "ui"):
        value = _section_str(data, section, "language")
        if value in UI_LANGUAGES:
            return value
    return None


def user_language(config: dict[str, Any] | None = None) -> str:
    """The user's language: configured, else guessed from the locale, else English."""
    configured = configured_language(config)
    if configured:
        return configured
    locale = os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG", "")
    return "it" if locale.lower().startswith("it") else "en"


def defaults_git(config: dict[str, Any] | None = None) -> dict[str, str]:
    """``[defaults.git]``: the conventions proposed for new projects."""
    data = load_user_config() if config is None else config
    table = data.get("defaults")
    git = table.get("git") if isinstance(table, dict) else None
    keys = ("branch_pattern", "commit_style", "merge", "push")
    if not isinstance(git, dict):
        return {}
    return {k: v for k, v in git.items() if k in keys and isinstance(v, str) and v}


PUSH_MODES = ("manual", "on-stop", "auto")

#: The editors looked for, in this order, when ``[user] editor`` is empty.
EDITOR_CANDIDATES: tuple[str, ...] = ("code", "codium", "cursor", "zed", "subl")

#: The editors chassis offers in Settings › Editor, as (command on PATH, label).
#: Terminal editors are left out: the button opens a window on the project.
KNOWN_EDITORS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("code",), "VS Code"),
    (("codium", "vscodium"), "VSCodium"),
    (("cursor",), "Cursor"),
    (("zed",), "Zed"),
    (("subl", "sublime_text"), "Sublime Text"),
    (("idea",), "IntelliJ IDEA"),
    (("pycharm",), "PyCharm"),
    (("webstorm",), "WebStorm"),
    (("clion",), "CLion"),
    (("goland",), "GoLand"),
    (("rider",), "Rider"),
    (("phpstorm",), "PhpStorm"),
    (("rubymine",), "RubyMine"),
    (("datagrip",), "DataGrip"),
    (("fleet",), "Fleet"),
    (("gedit",), "gedit"),
    (("kate",), "Kate"),
)
#: JetBrains Toolbox writes one launch script per IDE here, named after the IDE.
TOOLBOX_SCRIPTS = "~/.local/share/JetBrains/Toolbox/scripts"
#: Flatpak exports one launcher per app id, system-wide and for the user.
FLATPAK_EXPORTS = ("/var/lib/flatpak/exports/bin", "~/.local/share/flatpak/exports/bin")
#: The flatpak app ids of the editors above (the ones this project knows).
FLATPAK_EDITORS: dict[str, str] = {
    "com.visualstudio.code": "VS Code",
    "com.vscodium.codium": "VSCodium",
    "com.jetbrains.IntelliJ-IDEA-Ultimate": "IntelliJ IDEA",
    "com.jetbrains.IntelliJ-IDEA-Community": "IntelliJ IDEA",
    "com.jetbrains.PyCharm-Professional": "PyCharm",
    "com.jetbrains.PyCharm-Community": "PyCharm",
    "com.jetbrains.WebStorm": "WebStorm",
    "com.jetbrains.CLion": "CLion",
    "com.jetbrains.GoLand": "GoLand",
    "dev.zed.Zed": "Zed",
    "com.sublimetext.SublimeText": "Sublime Text",
    "org.gnome.gedit": "gedit",
    "org.kde.kate": "Kate",
}
#: Names a Toolbox script may have that the table above does not cover.
TOOLBOX_LABELS: dict[str, str] = {
    "aqua": "Aqua",
    "rustrover": "RustRover",
    "androidstudio": "Android Studio",
}


#: Where a .desktop file may live (system, user, flatpak exports).
DESKTOP_DIRS = (
    "/usr/share/applications",
    "/usr/local/share/applications",
    "~/.local/share/applications",
    "/var/lib/flatpak/exports/share/applications",
    "~/.local/share/flatpak/exports/share/applications",
)
#: Where the icon themes keep their app icons.
ICON_DIRS = (
    "/usr/share/icons/hicolor",
    "/usr/local/share/icons/hicolor",
    "~/.local/share/icons/hicolor",
    "/var/lib/flatpak/exports/share/icons/hicolor",
    "~/.local/share/flatpak/exports/share/icons/hicolor",
)
ICON_PIXMAPS = ("/usr/share/pixmaps", "~/.local/share/pixmaps")
#: A data URL is sent with the settings: one icon, never more than this.
MAX_ICON_BYTES = 256 * 1024


#: One icon lookup per command, home and group of names for the life of the process: icons do
#: not change.
_ICON_CACHE: dict[tuple[str, str, tuple[str, ...]], str | None] = {}


def desktop_icon(command: str, home: Path | None = None, names: Sequence[str] = ()) -> str | None:
    """The icon of an editor's ``.desktop`` file, as a data URL; ``None`` when none is found.

    The desktop entry is matched by the executable's name (``code`` -> ``code.desktop``), by any
    of ``names`` (the other commands the same editor answers to: ``subl`` finds
    ``sublime_text.desktop``) or by the app id flatpak exports use (``com.visualstudio.code``).
    Its ``Icon=`` is a name in an icon theme or an absolute path; the file is embedded so the UI
    needs no second request.
    """
    key = (command, str(home or ""), tuple(names))
    if key in _ICON_CACHE:
        return _ICON_CACHE[key]
    found = _find_desktop_icon(command, names, home)
    _ICON_CACHE[key] = found
    return found


def _find_desktop_icon(
    command: str, names: Sequence[str] = (), home: Path | None = None
) -> str | None:
    """The lookup behind :func:`desktop_icon`, read once per command and group of names."""
    root = Path.home() if home is None else Path(home)
    wanted = {Path(name).name for name in (command, *names)}
    lowered = {name.lower() for name in wanted}
    for folder in DESKTOP_DIRS:
        base = Path(folder).expanduser() if home is None else _under(root, folder)
        try:
            entries = sorted(base.glob("*.desktop"))
        except OSError:
            continue
        for entry in entries:
            if entry.stem not in wanted | lowered and not _desktop_runs(entry, wanted):
                continue
            icon = _desktop_icon_name(entry)
            found = _icon_data(icon, root, home)
            if found:
                return found
    return None


def _under(root: Path, folder: str) -> Path:
    """*folder* under the fake home of a test, or the real path."""
    if not folder.startswith("~/"):
        return Path(folder)
    return root / folder[2:]


def _desktop_runs(entry: Path, names: set[str]) -> bool:
    """Whether the entry's ``Exec`` names the same executable as one of *names*."""
    try:
        text = entry.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    for line in text.splitlines():
        if line.startswith("Exec="):
            first = line[5:].strip().split(" ")[0].strip('"')
            return Path(first).name in names
    return False


def _desktop_icon_name(entry: Path) -> str:
    """The ``Icon=`` value of a desktop entry (empty when it has none)."""
    try:
        text = entry.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    for line in text.splitlines():
        if line.startswith("Icon="):
            return line[5:].strip()
    return ""


def _icon_data(icon: str, root: Path, home: Path | None) -> str | None:
    """A theme icon name or an absolute path, as a ``data:`` URL (only png and svg)."""
    if not icon:
        return None
    if icon.startswith("/"):
        return _icon_file(Path(icon))
    candidates: list[Path] = []
    for folder in ICON_DIRS:
        base = Path(folder).expanduser() if home is None else _under(root, folder)
        # The scalable svg first, then the app icons by size (the largest first).
        candidates.extend(sorted(base.glob(f"scalable/apps/{icon}.svg")))
        sizes = sorted(base.glob(f"*/apps/{icon}.png"), reverse=True)
        candidates.extend(sizes[:1])
    for folder in ICON_PIXMAPS:
        base = Path(folder).expanduser() if home is None else _under(root, folder)
        candidates.extend(base.glob(f"{icon}.png"))
    for path in candidates:
        found = _icon_file(path)
        if found:
            return found
    return None


def _icon_file(path: Path) -> str | None:
    """One icon file as a data URL; ``None`` when it is too big or not a png/svg."""
    kind = {"png": "image/png", "svg": "image/svg+xml"}.get(path.suffix.lower().lstrip("."))
    if kind is None:
        return None
    try:
        if path.stat().st_size > MAX_ICON_BYTES:
            return None
        payload = base64.b64encode(path.read_bytes()).decode("ascii")
    except OSError:
        return None
    return f"data:{kind};base64,{payload}"


def detect_editors(
    which: Callable[[str], str | None] = shutil.which, home: Path | None = None
) -> list[dict[str, str]]:
    """The editors installed on this machine: on PATH, in JetBrains Toolbox, in flatpak exports.

    One entry per editor, ``{"command", "label", "icon"}``; the command is what Settings stores
    and what the session card runs, the icon a data URL from its .desktop file or
    ``None`` (the UI then draws a generic editor icon).
    """
    root = Path.home() if home is None else Path(home)
    found: list[dict[str, str]] = []
    seen: set[str] = set()

    def add(command: str, label: str, names: Sequence[str] = ()) -> None:
        if command and label not in seen:
            seen.add(label)
            icon = desktop_icon(command, home, names) or ""
            found.append({"command": command, "label": label, "icon": icon})

    for names, label in KNOWN_EDITORS:
        for name in names:
            path = which(name)
            if path:
                add(path, label, names)
                break
    toolbox = Path(TOOLBOX_SCRIPTS).expanduser() if home is None else root / TOOLBOX_SCRIPTS[2:]
    labels = {name: label for names, label in KNOWN_EDITORS for name in names}
    try:
        scripts = sorted(toolbox.iterdir())
    except OSError:
        scripts = []
    for script in scripts:
        if script.is_file() and os.access(script, os.X_OK):
            name = script.name.lower()
            add(str(script), labels.get(name) or TOOLBOX_LABELS.get(name) or script.name)
    for folder in FLATPAK_EXPORTS:
        base = Path(folder).expanduser()
        if not base.is_dir():
            continue
        for app, label in FLATPAK_EDITORS.items():
            launcher = base / app
            if launcher.is_file():
                add(str(launcher), label)
    return found


def editor_command(config: dict[str, Any] | None = None) -> str:
    """``[user] editor``: the command Settings › General sets; empty when unset."""
    data = load_user_config() if config is None else config
    return _section_str(data, "user", "editor") or ""


def editor_path(command: str = "", which: Callable[[str], str | None] = shutil.which) -> str | None:
    """The editor's executable: the command set when it can be run, else the first known on PATH."""
    wanted = command.strip()
    if wanted:
        return which(wanted)
    return next((found for name in EDITOR_CANDIDATES if (found := which(name))), None)


def memory_settings(config: dict[str, Any] | None = None) -> dict[str, str]:
    """``[memory] remote``, ``push`` (``manual``, ``on-stop`` or ``auto``), ``backup`` (the one
    repository holding every memory) and ``backup_dir`` (a folder for the backup file).

    Without a valid ``push``: ``auto`` when a remote or a backup is set, else ``manual``.
    """
    data = load_user_config() if config is None else config
    found = data.get("memory")
    table: dict[str, Any] = found if isinstance(found, dict) else {}
    remote = table.get("remote")
    push = table.get("push")
    remote = remote.strip() if isinstance(remote, str) else ""

    def text(key: str) -> str:
        value = table.get(key)
        return value.strip() if isinstance(value, str) else ""

    default = "auto" if remote or text("backup") else "manual"
    return {
        "remote": remote,
        "push": push if push in PUSH_MODES else default,
        "backup": text("backup"),
        "backup_dir": text("backup_dir"),
    }


def backup_url(config_file: Path | None = None) -> str:
    """``[memory] backup`` in *config_file* (else the user's ``config.toml``), empty when unset."""
    return memory_settings(load_user_config(config_file))["backup"]


#: ``[memory]`` keys of the end-of-session extraction and their defaults.
EXTRACTION_IDLE_MINUTES = 30
EXTRACTION_MIN_TURNS = 2
EXTRACTION_STOP_MIN_TURNS = 3


def _positive(value: Any, default: int) -> int:
    return (
        value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else default
    )


def extraction_settings(config: dict[str, Any] | None = None) -> dict[str, Any]:
    """``[memory] extraction`` (``on`` or ``off``), ``extraction_connection``/``extraction_model``
    (empty: chassis picks), ``extraction_idle_minutes`` (an open orchestrator is extracted after
    this long idle) and ``extraction_min_turns`` (shorter sessions are skipped);
    ``extraction_stop_min_turns``: a stop extracts only a tail of at least this many turns."""
    data = load_user_config() if config is None else config
    found = data.get("memory")
    table: dict[str, Any] = found if isinstance(found, dict) else {}

    def text(key: str) -> str:
        value = table.get(key)
        return value.strip() if isinstance(value, str) else ""

    return {
        "enabled": text("extraction") != "off",
        "connection": text("extraction_connection"),
        "model": text("extraction_model"),
        "idle_minutes": _positive(table.get("extraction_idle_minutes"), EXTRACTION_IDLE_MINUTES),
        "min_turns": _positive(table.get("extraction_min_turns"), EXTRACTION_MIN_TURNS),
        "stop_min_turns": _positive(
            table.get("extraction_stop_min_turns"), EXTRACTION_STOP_MIN_TURNS
        ),
    }


# --- channel loop limit ([channels] loop_limit) ---


def loop_limit(config_file: Path) -> int:
    """``[channels] loop_limit`` of ``config.toml`` (a choice about the user's agents, not about
    one repository); the default when it is missing or not usable."""
    table = tomlfile.read(config_file).get("channels")
    value = table.get("loop_limit") if isinstance(table, dict) else None
    return cast(int, value) if projectconf.is_loop_limit(value) else projectconf.DEFAULT_LOOP_LIMIT


def set_loop_limit(config_file: Path, value: Any) -> int:
    """Validate and store the loop limit; ``InvalidConf`` when it is not a usable number."""
    clean = projectconf.validate_loop_limit(value)
    tomlfile.update(config_file.parent, config_file, {"channels": {"loop_limit": clean}})
    return clean
