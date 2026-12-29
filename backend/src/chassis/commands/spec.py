"""``chassis spec``: archive a finished task spec."""

from __future__ import annotations

import argparse

from ..core.discovery import NOT_A_PROJECT, DiscoveryError
from ..memory import specs
from ..runs.spec_cleanup import finish_spec
from . import common, output


def spec_archive(args: argparse.Namespace) -> int:
    meta = common.project_meta(args.root)
    if meta is None:
        raise DiscoveryError(NOT_A_PROJECT)
    root = meta.resolve().parent
    try:
        result = finish_spec(root, meta, args.id)
    except specs.SpecError as exc:
        output.emit([("error", "spec", str(exc))])
        return common.EXIT_ERROR
    rows = [("ok", "spec", f"{args.id} archived to {result['archived_to']}")]
    for item in result["worktrees"]:
        if item["status"] == "removed":
            rows.append(("ok", "spec", f"worktree removed: {item['path']}"))
        else:
            rows.append(("warn", "spec", f"worktree kept: {item['path']} ({item['reason']})"))
    output.emit(rows)
    return common.EXIT_OK
