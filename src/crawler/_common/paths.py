"""Paths in one spelling: absolute, with forward slashes on every platform."""

from __future__ import annotations

import os

__all__ = ["is_directory_entry", "is_real_directory", "normalize_path", "to_posix"]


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


def is_real_directory(path: str) -> bool:
    """Return whether `path` is a directory and not a link to one."""
    return os.path.isdir(path) and not os.path.islink(path)


def is_directory_entry(entry: os.DirEntry[str], *, follow_symlinks: bool) -> bool:
    """Return whether `entry` is a directory, or a link to one if links are followed.

    A link that points to itself makes `DirEntry.is_dir` raise an error, which would end
    the loop over its neighbors. It leads nowhere, so it counts as a broken link does.
    """
    try:
        return entry.is_dir(follow_symlinks=follow_symlinks)
    except OSError:
        return False
