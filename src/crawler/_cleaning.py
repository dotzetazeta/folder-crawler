"""Finding and deleting cache and junk files without touching environments."""

from __future__ import annotations

import fnmatch
import logging
import os
import re
import shutil
from collections.abc import Callable
from collections.abc import Iterable
from dataclasses import dataclass
from dataclasses import field
from dataclasses import replace
from pathlib import Path

from crawler._progress import ProgressMeter
from crawler._protection import ProtectedPaths
from crawler._protection import is_protected_dir
from crawler._scanning import ScanOptions
from crawler._scanning import is_empty_directory
from crawler._scanning import iter_directories
from crawler._scanning import to_posix

__all__ = [
    "CacheItems",
    "build_name_matcher",
    "delete_path",
    "find_cache_items",
    "remove_empty_directories",
]

logger = logging.getLogger(__name__)


@dataclass
class CacheItems:
    """Cache directories and junk files found below a root."""

    directories: list[str] = field(default_factory=list)
    files: list[str] = field(default_factory=list)


def build_name_matcher(patterns: Iterable[str]) -> Callable[[str], bool]:
    """Return a function that tests a file or directory name against `patterns`."""
    translated = [fnmatch.translate(pattern) for pattern in patterns]
    if not translated:
        return _match_nothing
    combined = re.compile("|".join(translated))

    def matches(name: str) -> bool:
        return combined.match(name) is not None

    return matches


def find_cache_items(
    root: str,
    dir_patterns: Iterable[str],
    file_patterns: Iterable[str],
    options: ScanOptions | None = None,
    *,
    show_progress: bool = False,
) -> CacheItems:
    """Return the cache directories and files below `root` without deleting them.

    A matching directory is reported and not entered. Version control data and
    Python environments (see `PROTECTED_DIR_NAMES` and `ENVIRONMENT_MARKERS`)
    are never entered, so nothing inside them is ever reported. When `root`
    itself lies in such a directory, nothing is reported at all.
    """
    settings = options if options is not None else ScanOptions()
    found = CacheItems()
    if ProtectedPaths().contains_dir(to_posix(root)):
        logger.warning("Not cleaning %s, it is inside a protected directory", root)
        return found

    is_cache_dir = build_name_matcher(dir_patterns)
    is_cache_file = build_name_matcher(file_patterns)
    pending = [root]
    with ProgressMeter(
        "Looking for caches", unit="directories", enabled=show_progress
    ) as meter:
        while pending:
            directory = pending.pop()
            for entry in _list_directory(directory):
                path = to_posix(entry.path)
                if not entry.is_dir(follow_symlinks=settings.follow_symlinks):
                    if is_cache_file(entry.name) and not entry.is_symlink():
                        found.files.append(path)
                    continue
                if entry.name in settings.ignore_dirs or is_protected_dir(path):
                    continue
                if is_cache_dir(entry.name):
                    found.directories.append(path)
                elif settings.recursive:
                    pending.append(entry.path)
            meter.advance()
    return found


def delete_path(path: str) -> None:
    """Delete a file, symlink or directory tree, raising `OSError` on failure."""
    target = Path(path)
    if target.is_dir() and not target.is_symlink():
        shutil.rmtree(target)
    else:
        target.unlink()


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


def _list_directory(directory: str) -> list[os.DirEntry[str]]:
    try:
        with os.scandir(directory) as entries:
            return list(entries)
    except OSError as exc:
        logger.warning("Cannot read directory %s (%s)", to_posix(directory), exc)
        return []


def _match_nothing(_name: str) -> bool:
    return False
