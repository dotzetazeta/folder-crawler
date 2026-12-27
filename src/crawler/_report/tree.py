"""Rendering of a directory as a text tree."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from dataclasses import field
from pathlib import Path

from crawler._common.paths import is_directory_entry
from crawler._common.paths import to_posix
from crawler._common.sizes import human_size
from crawler._scan.sorting import SortBy
from crawler._scan.sorting import SortOrder
from crawler._scan.sorting import make_sort_key
from crawler._scan.walk import ScanOptions

__all__ = ["TreeRenderer"]

logger = logging.getLogger(__name__)


@dataclass
class TreeRenderer:
    """Render `root` as lines such as `├── name`, directories before files.

    `max_depth=1` shows only the entries directly inside `root`. Hidden entries
    are shown unless `show_hidden` is false. `options` decides which directories
    are ignored and whether symlinked directories are followed.
    """

    root: str
    options: ScanOptions = field(default_factory=ScanOptions)
    max_depth: int | None = None
    show_hidden: bool = True
    show_size: bool = False
    sort_by: SortBy = "name"
    sort_order: SortOrder = "asc"

    def render(self) -> list[str]:
        """Return the lines of the tree, starting with the name of the root."""
        lines = [f"{Path(self.root).name or self.root}/"]
        self._walk(self.root, prefix="", depth=1, lines=lines)
        return lines

    def _walk(self, directory: str, prefix: str, depth: int, lines: list[str]) -> None:
        if self.max_depth is not None and depth > self.max_depth:
            return

        entries = self._list_entries(directory)
        for index, entry in enumerate(entries):
            is_last = index == len(entries) - 1
            is_directory = self._is_directory(entry)
            connector = "└── " if is_last else "├── "
            lines.append(f"{prefix}{connector}{self._label(entry, is_directory)}")
            if is_directory:
                child_prefix = prefix + ("    " if is_last else "│   ")
                self._walk(entry.path, child_prefix, depth + 1, lines)

    def _list_entries(self, directory: str) -> list[os.DirEntry[str]]:
        try:
            with os.scandir(directory) as scanner:
                entries = [entry for entry in scanner if self._is_shown(entry)]
        except OSError as exc:
            logger.warning("Cannot read directory %s (%s)", to_posix(directory), exc)
            return []

        sort_key = make_sort_key(self.sort_by)
        is_descending = self.sort_order == "desc"
        entries.sort(key=lambda entry: sort_key(entry.path), reverse=is_descending)

        directories = [entry for entry in entries if self._is_directory(entry)]
        files = [entry for entry in entries if not self._is_directory(entry)]
        return directories + files

    def _is_shown(self, entry: os.DirEntry[str]) -> bool:
        if not self.show_hidden and entry.name.startswith("."):
            return False
        is_ignored = entry.name in self.options.ignore_dirs
        return not (is_ignored and self._is_directory(entry))

    def _is_directory(self, entry: os.DirEntry[str]) -> bool:
        return is_directory_entry(entry, follow_symlinks=self.options.follow_symlinks)

    def _label(self, entry: os.DirEntry[str], is_directory: bool) -> str:
        if is_directory:
            return f"{entry.name}/"
        if not self.show_size:
            return entry.name
        try:
            size = human_size(entry.stat(follow_symlinks=False).st_size)
        except OSError:
            size = "unreadable"
        return f"{entry.name}  ({size})"
