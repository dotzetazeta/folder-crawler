"""Compare the files of two folders by their place and content."""

from __future__ import annotations

import filecmp
import os
from collections.abc import Mapping
from dataclasses import dataclass
from dataclasses import field

from crawler._common.progress import ProgressMeter

__all__ = ["Comparison", "compare_files"]


@dataclass(frozen=True)
class Comparison:
    """How another folder differs. All paths are relative to the two folders.

    `missing` files are not in the other folder, `extra` files are only there, and
    `different` files are in both with other content.
    """

    missing: list[str] = field(default_factory=list)
    extra: list[str] = field(default_factory=list)
    different: list[str] = field(default_factory=list)

    @property
    def is_same(self) -> bool:
        """Return whether both folders hold the same files."""
        return not (self.missing or self.extra or self.different)


def compare_files(
    files: Mapping[str, str], others: Mapping[str, str], *, show_progress: bool = False
) -> Comparison:
    """Compare two folders, each given as relative path to full path."""
    shared = sorted(files.keys() & others.keys())
    different: list[str] = []
    with ProgressMeter("Comparing", total=len(shared), enabled=show_progress) as meter:
        for relative in meter.track(shared):
            if not _is_same_content(files[relative], others[relative]):
                different.append(relative)
    return Comparison(
        missing=sorted(files.keys() - others.keys()),
        extra=sorted(others.keys() - files.keys()),
        different=different,
    )


def _is_same_content(path: str, other: str) -> bool:
    if os.path.getsize(path) != os.path.getsize(other):
        return False
    return filecmp.cmp(path, other, shallow=False)
