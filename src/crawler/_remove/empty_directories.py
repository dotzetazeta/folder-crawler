"""Remove directories that hold nothing, or only other empty directories."""

from __future__ import annotations

import logging
from dataclasses import replace
from pathlib import Path

from crawler._scan.protection import ProtectedPaths
from crawler._scan.walk import ScanOptions
from crawler._scan.walk import is_empty_directory
from crawler._scan.walk import iter_directories

__all__ = ["remove_empty_directories"]

logger = logging.getLogger(__name__)


def remove_empty_directories(
    root: str,
    options: ScanOptions,
    failed: dict[str, str],
    *,
    dry_run: bool = False,
) -> list[str]:
    """Remove the empty directories below `root`, deepest first, and return them.

    Directories that only held empty directories go too. What could not be removed is
    added to `failed` with the reason.
    """
    if ProtectedPaths().contains_dir(root):
        logger.warning("Not cleaning %s, it is a protected directory", root)
        return []
    directories = iter_directories(root, replace(options, skip_protected=True))
    removed: dict[str, None] = {}
    verb = "Would remove" if dry_run else "Removing"
    for directory in sorted(directories, key=_depth, reverse=True):
        if not is_empty_directory(directory, ignoring=removed):
            continue
        logger.info("%s empty directory %s", verb, directory)
        if not dry_run:
            try:
                Path(directory).rmdir()
            except OSError as exc:
                logger.warning("Could not remove %s: %s", directory, exc)
                failed[directory] = str(exc)
                continue
        removed[directory] = None
    return list(removed)


def _depth(path: str) -> int:
    return path.count("/")
