"""Delete files and directories for good, or move them to the recycle bin."""

from __future__ import annotations

import logging
import os
import shutil
from collections.abc import Sequence
from pathlib import Path

from send2trash import send2trash

from crawler._common.changes import Outcome
from crawler._common.paths import is_real_directory
from crawler._common.progress import ProgressMeter

__all__ = ["delete_path", "remove_paths"]

logger = logging.getLogger(__name__)


def remove_paths(
    paths: Sequence[str],
    outcome: Outcome,
    *,
    to_trash: bool = False,
    dry_run: bool = False,
    show_progress: bool = False,
) -> None:
    """Delete files and directory trees, or move them to the recycle bin."""
    verb = "Moving to the recycle bin" if to_trash else "Removing"
    if dry_run:
        verb = "Would remove"
    with ProgressMeter("Removing", total=len(paths), enabled=show_progress) as meter:
        for path in meter.track(paths):
            if _is_below(path, outcome.directories):
                # It went with its directory.
                outcome.done[path] = path
                continue
            if not os.path.lexists(path):
                logger.warning("Could not remove %s: missing", path)
                outcome.failed[path] = "missing"
                continue
            is_directory = is_real_directory(path)
            logger.info("%s %s", verb, path)
            try:
                if not dry_run:
                    _delete(path, to_trash=to_trash)
            except OSError as exc:
                logger.warning("Could not remove %s: %s", path, exc)
                outcome.failed[path] = str(exc)
                continue
            outcome.done[path] = path
            if is_directory:
                outcome.directories.add(path)


def delete_path(path: str) -> None:
    """Delete a file, symlink or directory tree, raising `OSError` on failure."""
    target = Path(path)
    if target.is_dir() and not target.is_symlink():
        shutil.rmtree(target)
    else:
        target.unlink()


def _is_below(path: str, directories: set[str]) -> bool:
    for parent in Path(path).parents:
        if parent.as_posix() in directories:
            return True
    return False


def _delete(path: str, *, to_trash: bool) -> None:
    if to_trash:
        # The recycle bin of Windows wants backslashes.
        send2trash(os.path.normpath(path))
        return
    delete_path(path)
