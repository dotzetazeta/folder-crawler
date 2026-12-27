"""Summary statistics for a list of scanned paths."""

from __future__ import annotations

import os
from collections.abc import Iterable
from collections.abc import Sequence
from dataclasses import asdict
from dataclasses import dataclass
from dataclasses import field

from crawler._common.categories import categorize
from crawler._common.progress import ProgressMeter
from crawler._common.sizes import human_size

__all__ = ["Summary", "Tally", "summarize"]

NO_EXTENSION = "<no ext>"

JsonValue = str | int | list[str] | dict[str, dict[str, int]]


@dataclass
class Tally:
    """Number of files and their total size in bytes."""

    count: int = 0
    size: int = 0


@dataclass
class Summary:
    """File count, total size, and breakdowns by extension and by category.

    The breakdowns are ordered from the largest total size to the smallest.
    """

    roots: list[str]
    file_count: int = 0
    total_size: int = 0
    by_extension: dict[str, Tally] = field(default_factory=dict)
    by_category: dict[str, Tally] = field(default_factory=dict)

    @property
    def total_size_human(self) -> str:
        """Return the total size as a human-readable string."""
        return human_size(self.total_size)

    def to_dict(self) -> dict[str, JsonValue]:
        """Return the summary as plain values, ready for `json.dumps`."""
        result: dict[str, JsonValue] = asdict(self)
        result["total_size_human"] = self.total_size_human
        return result


def summarize(
    roots: Sequence[str], paths: Iterable[str], *, show_progress: bool = False
) -> Summary:
    """Return the summary of the files in `paths`, skipping unreadable files."""
    summary = Summary(roots=list(roots))
    with ProgressMeter("Reading sizes", enabled=show_progress) as meter:
        for path in meter.track(paths):
            try:
                size = os.path.getsize(path)
            except OSError:
                continue
            summary.file_count += 1
            summary.total_size += size
            extension = os.path.splitext(path)[1].lower() or NO_EXTENSION
            _add_to_tally(summary.by_extension, extension, size)
            _add_to_tally(summary.by_category, categorize(path), size)

    summary.by_extension = _largest_first(summary.by_extension)
    summary.by_category = _largest_first(summary.by_category)
    return summary


def _add_to_tally(tallies: dict[str, Tally], key: str, size: int) -> None:
    tally = tallies.setdefault(key, Tally())
    tally.count += 1
    tally.size += size


def _largest_first(tallies: dict[str, Tally]) -> dict[str, Tally]:
    ordered = sorted(tallies.items(), key=lambda item: item[1].size, reverse=True)
    return dict(ordered)
