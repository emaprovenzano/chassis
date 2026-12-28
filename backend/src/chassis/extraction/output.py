"""Where an extraction goes: observations into the staging queue, the summary into a local file."""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

from ..core import logs, safefs
from ..memory.errors import StoreError
from ..memory.staging import StagingQueue
from .parse import SUMMARY_FIELDS, Extraction

SOURCE_PREFIX = "extraction/"
HEADINGS = {
    "request": "Request",
    "investigated": "Investigated",
    "learned": "Learned",
    "completed": "Completed",
    "next_steps": "Next steps",
}


def queue_observations(staging: StagingQueue, session_id: str, extraction: Extraction) -> list[int]:
    """Add each observation as a ``remember`` note, or an ``update`` note when it names a file.

    A note the queue refuses (a secret, say) is dropped alone, with a log line; the others stay.
    Returns the ids of the notes queued.
    """
    queued: list[int] = []
    for observation in extraction.observations:
        try:
            note_id = staging.add(
                observation.text,
                "update" if observation.target else "remember",
                observation.target,
                source=SOURCE_PREFIX + session_id,
                session_id=session_id,
            )
            queued.append(note_id)
        except StoreError as exc:
            logs.event(
                "extraction",
                "note.refused",
                level=logging.WARNING,
                session=session_id,
                code=exc.code,
            )
    return queued


def write_summary(
    meta_dir: Path,
    session_id: str,
    extraction: Extraction,
    now: datetime,
    notes: int,
    applied: int = 0,
) -> Path:
    """``<meta>/history/sessions/YYYY-MM-DD-<session id>.md`` (ignored by git, never loaded).

    A later extraction of the same session the same day is added at the end of the file.
    """
    path = meta_dir / "history" / "sessions" / f"{now:%Y-%m-%d}-{session_id}.md"
    sections = [f"## {HEADINGS[f]}\n{extraction.summary[f] or '-'}" for f in SUMMARY_FIELDS]
    head = f"# Session {session_id}\n" if not path.exists() else "\n---\n"
    done = f"Extracted {now:%Y-%m-%d %H:%M}; {notes} notes queued, {applied} applied."
    body = "\n\n".join([f"{head}{done}", *sections])
    safefs.append_text(meta_dir, path, body + "\n")
    return path
