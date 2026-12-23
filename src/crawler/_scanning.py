"""Fast, low-memory directory traversal built on `os.scandir`.

Everything here is lazy. The only state kept while walking is the list of
directories still to visit, so memory grows with the breadth of the tree rather
than with the number of files.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Collection
from collections.abc import Iterator
from dataclasses import dataclass

from crawler._protection import is_protected_dir

__all__ = [
    "ScanOptions",
    "is_empty_directory",
    "iter_directories",
    "iter_paths",
    "normalize_path",
    "to_posix",
    "walk_entries",
    "walk_paths",
]

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ScanOptions:
    """Settings that decide which directories a traversal enters.

    By default every file is found: nothing is ignored, and hidden files and
    directories are included. `ignore_dirs` holds directory names that are never
    entered (`DEFAULT_IGNORE_DIRS` is a ready-made list). Symlinked directories
    are skipped unless `follow_symlinks` is true. `skip_protected` keeps the
    traversal out of version control data and Python environments. The public API takes
    these settings as plain keywords.
    """

    recursive: bool = True
    ignore_dirs: Collection[str] = frozenset()
    follow_symlinks: bool = False
    skip_protected: bool = False

    def __post_init__(self) -> None:
        names = self.ignore_dirs
        if isinstance(names, str):
            names = [names]
        # A frozen dataclass can only normalize a field through object.__setattr__.
        object.__setattr__(self, "ignore_dirs", frozenset(names))


def to_posix(path: str) -> str:
    """Return `path` with forward slashes on every platform.

    This is a plain string replace because `Path.as_posix()` is far too slow to
    run once per scanned file.
    """
    if os.sep == "/":
        return path
    return path.replace(os.sep, "/")


def normalize_path(path: str | os.PathLike[str]) -> str:
    """Return `path` as an absolute, posix-style string, keeping symlinks as is."""
    expanded = os.path.expanduser(os.fspath(path))
    return to_posix(os.path.abspath(expanded))


def walk_entries(
    start: str, options: ScanOptions | None = None
) -> Iterator[tuple[os.DirEntry[str], bool]]:
    """Yield `(entry, is_directory)` for everything below `start`.

    Ignored and protected directories are neither yielded nor entered.
    Unreadable directories are logged and skipped.
    """
    settings = options if options is not None else ScanOptions()
    pending = [start]
    while pending:
        directory = pending.pop()
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    is_directory = _classify(entry, settings)
                    if is_directory is None:
                        continue
                    yield entry, is_directory
                    if is_directory and settings.recursive:
                        pending.append(entry.path)
        except OSError as exc:
            logger.warning("Cannot read directory %s (%s)", to_posix(directory), exc)


def iter_paths(
    start: str | os.PathLike[str],
    *,
    recursive: bool = True,
    ignore_dirs: str | Collection[str] = (),
    follow_symlinks: bool = False,
    include_dirs: bool = False,
) -> Iterator[str]:
    """Yield the files below `start` one at a time, as posix-style paths.

    Nothing is collected or sorted, so this works for trees of any size.
    `ignore_dirs` holds names of directories that are not entered. With
    `include_dirs`, directories are yielded as well.
    """
    options = ScanOptions(
        recursive=recursive,
        ignore_dirs=ignore_dirs,
        follow_symlinks=follow_symlinks,
    )
    yield from walk_paths(normalize_path(start), options, include_dirs=include_dirs)


def walk_paths(
    start: str, options: ScanOptions | None = None, *, include_dirs: bool = False
) -> Iterator[str]:
    """Yield the paths below `start` that `options` let through."""
    for entry, is_directory in walk_entries(start, options):
        if include_dirs or not is_directory:
            yield to_posix(entry.path)


def iter_directories(start: str, options: ScanOptions | None = None) -> Iterator[str]:
    """Yield the posix-style paths of the directories below `start`."""
    for entry, is_directory in walk_entries(start, options):
        if is_directory:
            yield to_posix(entry.path)


def is_empty_directory(directory: str, ignoring: Collection[str] = ()) -> bool:
    """Return whether `directory` has no entries apart from the paths in `ignoring`.

    `ignoring` lets a dry run treat directories it would have removed as gone.
    """
    try:
        with os.scandir(directory) as entries:
            for entry in entries:
                if to_posix(entry.path) not in ignoring:
                    return False
    except OSError:
        return False
    return True


def _classify(entry: os.DirEntry[str], options: ScanOptions) -> bool | None:
    """Return whether `entry` is a directory, or `None` when it must be skipped."""
    if entry.is_dir(follow_symlinks=options.follow_symlinks):
        if entry.name in options.ignore_dirs:
            return None
        if options.skip_protected and is_protected_dir(to_posix(entry.path)):
            return None
        return True
    if entry.is_symlink() and entry.is_dir():
        # A symlinked directory that is deliberately not followed.
        return None
    return False
