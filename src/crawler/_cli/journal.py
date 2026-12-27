"""Remember the moves and renames of the command line, for `crawler undo`.

The journal is one small file in the user's own state directory. It holds the paths of
the last changes and nothing else.
"""

from __future__ import annotations

import json
import logging
import os
import sys
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import TypedDict

from crawler._common.atomic import write_text_atomic
from crawler._exceptions import CrawlerError

__all__ = ["Change", "journal_path", "read_changes", "record_change", "write_changes"]

logger = logging.getLogger(__name__)

# Older changes are forgotten; their files have most likely moved on.
_MAX_CHANGES = 20


class Change(TypedDict):
    """One change of the journal: when it was made, and the old and new paths."""

    at: str
    moved: dict[str, str]


def journal_path() -> Path:
    """Return the file that holds the last changes."""
    home = Path.home()
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or home / "AppData" / "Local")
    elif sys.platform == "darwin":
        base = home / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_STATE_HOME") or home / ".local" / "state")
    return base / "folder-crawler" / "changes.json"


def record_change(steps: Sequence[dict[str, str]]) -> None:
    """Add the moves and renames of one command, step by step, to the journal."""
    moved = _join_steps(steps)
    if not moved:
        return
    change = Change(at=datetime.now().isoformat(timespec="seconds"), moved=moved)
    try:
        write_changes([*read_changes(), change])
    except (CrawlerError, OSError) as exc:
        # The files are moved already, so this must not look like a failure.
        logger.warning("This change cannot be undone with 'crawler undo': %s", exc)


def read_changes() -> list[Change]:
    """Return the changes in the journal, the last one at the end."""
    path = journal_path()
    try:
        changes: list[Change] = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except ValueError as exc:
        raise CrawlerError(f"Damaged journal, delete it: {path}") from exc
    return changes


def write_changes(changes: Sequence[Change]) -> None:
    """Replace the journal with the newest of `changes`."""
    path = journal_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(list(changes[-_MAX_CHANGES:]), ensure_ascii=False, indent=1)
    write_text_atomic(path, text)


def _join_steps(steps: Sequence[dict[str, str]]) -> dict[str, str]:
    """Return where each file was before the first step, and where it is now."""
    origins: dict[str, str] = {}
    for step in steps:
        found = {target: origins.pop(old, old) for old, target in step.items()}
        origins.update(found)
    return {origin: place for place, origin in origins.items()}
