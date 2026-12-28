"""Process control that works on Linux, macOS and Windows: groups, liveness, tree termination."""

from __future__ import annotations

import contextlib
import os
import shutil
import signal
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

WINDOWS = sys.platform == "win32"
PROC_FS = Path("/proc/self/stat").exists()
if WINDOWS:
    # Windows looks for a program in the current folder first, and that may be a cloned repo: this
    # takes the folder out of the search, here and in every child.
    os.environ.setdefault("NoDefaultCurrentDirectoryInExePath", "1")


class ExecutableNotFound(FileNotFoundError):
    """A command to spawn is not installed (an ``OSError``, like a failed ``exec``)."""


def resolve_executable(command: str) -> str:
    """The full path of *command* on this machine, honouring ``PATHEXT`` on Windows.

    ``CreateProcess`` finds ``.exe`` files only; ``which`` also finds the ``.cmd`` shims that npm
    and most agent installers create. A relative ``PATH`` entry is skipped: it would name a program
    of the folder chassis happens to run in.
    """
    entries = os.environ.get("PATH", os.defpath).split(os.pathsep)
    path = os.pathsep.join(entry for entry in entries if os.path.isabs(entry))
    found = shutil.which(command, path=path)
    if found is None:
        raise ExecutableNotFound(f"{command} is not installed or not on PATH")
    return found


def python_module(module: str, *args: str) -> list[str]:
    """Start one of chassis's own modules with this interpreter, without the current folder on
    ``sys.path``: ``-P`` stops a ``chassis/`` folder or a ``tomllib.py`` in the folder chassis was
    started in from running before chassis's own code."""
    return [sys.executable, "-P", "-m", module, *args]


def spawn_argv(executable: str, args: Sequence[str] = ()) -> list[str]:
    """The argv that runs *executable* (from :func:`resolve_executable`) with *args*.

    A batch file cannot be started directly on Windows: it goes through ``cmd.exe /c``.
    """
    if WINDOWS and executable.lower().endswith((".cmd", ".bat")):
        return [shutil.which("cmd.exe") or "cmd.exe", "/c", executable, *args]
    return [executable, *args]


def group_kwargs(*, detached: bool = False) -> dict[str, Any]:
    """``Popen`` / ``create_subprocess_exec`` arguments that put the child in its own group.

    ``detached`` is for a child that must outlive the caller (on Windows: no console either).
    """
    if not WINDOWS:
        return {"start_new_session": True}
    flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP")  # noqa: B009 - Windows only
    if detached:
        flags |= getattr(subprocess, "DETACHED_PROCESS") | getattr(  # noqa: B009
            subprocess, "CREATE_NO_WINDOW"
        )
    return {"creationflags": flags}


def process_state(pid: int) -> str | None:
    """State letter of a process (``T`` stopped, ``Z`` zombie, ...); ``None`` when unknown."""
    if PROC_FS:
        try:
            text = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace")
            return text[text.rindex(")") + 2 :].split()[0]
        except (OSError, ValueError, IndexError):
            return None
    if WINDOWS:
        return None
    try:
        out = subprocess.run(
            ["ps", "-o", "state=", "-p", str(pid)],
            capture_output=True, text=True, timeout=5, check=False,
        ).stdout.strip()  # fmt: skip
    except (OSError, subprocess.SubprocessError):
        return None
    return out[:1] or None


def _windows_alive(pid: int) -> bool:
    import ctypes

    kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
    handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return bool(kernel32.GetLastError() == 5)  # access denied: it exists
    try:
        code = ctypes.c_ulong()
        ok = kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        return bool(ok and code.value == 259)  # STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


def pid_alive(pid: int) -> bool:
    """True while the process exists and has not exited (a zombie counts as gone)."""
    if pid <= 0:
        return False
    if WINDOWS:
        return _windows_alive(pid)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return process_state(pid) != "Z"


def terminate_tree(pid: int, *, force: bool = False) -> None:
    """Ask the process group led by ``pid`` to stop (``force``: kill it).

    On Windows there is no graceful signal for a console tree: ``taskkill /T /F`` ends it.
    A process or group that is already gone is not an error.
    """
    if WINDOWS:
        subprocess.run(
            [shutil.which("taskkill") or "taskkill", "/PID", str(pid), "/T", "/F"],
            capture_output=True, timeout=10, check=False,
        )  # fmt: skip
        return
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(pid, signal.SIGKILL if force else signal.SIGTERM)
