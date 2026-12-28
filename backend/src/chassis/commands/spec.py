"""``chassis spec``: archive a finished task spec."""

from __future__ import annotations

import argparse

from ..core.discovery import NOT_A_PROJECT, DiscoveryError, state_dir_for
from ..memory import specs
from ..memory.history import LOCK_FILE, exclusive
from . import common, output


def spec_archive(args: argparse.Namespace) -> int:
    meta = common.project_meta(args.root)
    if meta is None:
        raise DiscoveryError(NOT_A_PROJECT)
    try:
        with exclusive(state_dir_for(None, meta) / LOCK_FILE):
            result = specs.archive(meta, args.id)
    except specs.SpecError as exc:
        output.emit([("error", "spec", str(exc))])
        return common.EXIT_ERROR
    output.emit([("ok", "spec", f"{args.id} archived to {result['archived_to']}")])
    return common.EXIT_OK
