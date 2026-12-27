"""Recognize directories that bulk changes must never touch."""

from __future__ import annotations

import os
import posixpath

from crawler._common.defaults import ENVIRONMENT_MARKERS
from crawler._common.defaults import PROTECTED_DIR_NAMES

__all__ = ["ProtectedPaths", "is_environment_dir", "is_protected_dir"]


def is_environment_dir(directory: str) -> bool:
    """Return whether `directory` is the root of a Python environment."""
    for marker in ENVIRONMENT_MARKERS:
        if os.path.exists(os.path.join(directory, marker)):
            return True
    return False


def is_protected_dir(directory: str) -> bool:
    """Return whether `directory` holds version control data or an environment."""
    if posixpath.basename(directory) in PROTECTED_DIR_NAMES:
        return True
    return is_environment_dir(directory)


class ProtectedPaths:
    """Tell whether paths lie inside a protected directory.

    Every ancestor up to the file system root is checked, so a crawler rooted
    inside an environment treats everything below its root as protected. Results
    are cached per directory, which keeps the cost at a few `stat` calls per
    directory however many files it holds.
    """

    def __init__(self) -> None:
        self._is_inside: dict[str, bool] = {}

    def contains_file(self, path: str) -> bool:
        """Return whether the posix-style file `path` is in a protected directory."""
        return self.contains_dir(posixpath.dirname(path))

    def contains_dir(self, directory: str) -> bool:
        """Return whether `directory` is protected or inside a protected directory."""
        cached = self._is_inside.get(directory)
        if cached is not None:
            return cached

        result = is_protected_dir(directory)
        parent = posixpath.dirname(directory)
        if not result and parent != directory:
            result = self.contains_dir(parent)
        self._is_inside[directory] = result
        return result
