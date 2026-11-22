"""Optional criteria for searching a list of scanned paths."""

from __future__ import annotations

import fnmatch
import os
import re
from collections.abc import Iterable
from dataclasses import dataclass
from dataclasses import field
from datetime import datetime

from crawler._categories import CATEGORIES
from crawler._categories import categorize
from crawler._categories import normalize_extensions

__all__ = ["FileFilter", "coerce_datetime"]

_DATE_FORMATS = ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S")


def coerce_datetime(value: datetime | str | None) -> datetime | None:
    """Return `value` as a `datetime`, parsing `YYYY-MM-DD` with an optional time."""
    if value is None or isinstance(value, datetime):
        return value
    for date_format in _DATE_FORMATS:
        try:
            return datetime.strptime(value, date_format)
        except ValueError:
            continue
    raise ValueError(f"Unrecognized date format {value!r}, use YYYY-MM-DD")


@dataclass
class FileFilter:
    """Search criteria for `Crawler.find`. Every criterion that is set must match.

    A filter with no criteria matches every file.

    - `name`: substring of the file name, case-insensitive.
    - `extensions`: such as `[".py", "md"]`; the leading dot is optional.
    - `category`: one of `CATEGORIES`, such as `"images"`.
    - `glob`: fnmatch pattern matched against the file name, such as `"test_*.py"`.
    - `regex`: regular expression searched in the full posix-style path.
    - `modified_after`, `modified_before`: a `datetime` or `"YYYY-MM-DD"`.
    - `min_size`, `max_size`: size in bytes.

    `stat` is only called when a size or date criterion is set.
    """

    name: str | None = None
    extensions: Iterable[str] | None = None
    category: str | None = None
    glob: str | None = None
    regex: str | None = None
    modified_after: datetime | str | None = None
    modified_before: datetime | str | None = None
    min_size: int | None = None
    max_size: int | None = None

    _extensions: frozenset[str] | None = field(
        init=False, repr=False, compare=False, default=None
    )
    _pattern: re.Pattern[str] | None = field(
        init=False, repr=False, compare=False, default=None
    )
    _after: float | None = field(init=False, repr=False, compare=False, default=None)
    _before: float | None = field(init=False, repr=False, compare=False, default=None)

    def __post_init__(self) -> None:
        if self.category is not None and self.category not in CATEGORIES:
            raise ValueError(
                f"Unknown category {self.category!r}, expected one of {CATEGORIES}"
            )

        after = coerce_datetime(self.modified_after)
        before = coerce_datetime(self.modified_before)
        self._extensions = normalize_extensions(self.extensions)
        self._pattern = re.compile(self.regex) if self.regex else None
        self._after = after.timestamp() if after else None
        self._before = before.timestamp() if before else None

    @property
    def needs_stat(self) -> bool:
        """Return whether matching calls `stat`, which is slow on large trees."""
        criteria = (self.min_size, self.max_size, self._after, self._before)
        for criterion in criteria:
            if criterion is not None:
                return True
        return False

    def matches(self, path: str) -> bool:
        """Return whether the posix-style `path` satisfies every criterion."""
        file_name = os.path.basename(path)
        if self.name and self.name.lower() not in file_name.lower():
            return False
        if self._extensions:
            extension = os.path.splitext(file_name)[1].lower()
            if extension not in self._extensions:
                return False
        if self.category and categorize(path) != self.category:
            return False
        if self.glob and not fnmatch.fnmatch(file_name, self.glob):
            return False
        if self._pattern and not self._pattern.search(path):
            return False
        return self._matches_stat(path)

    def _matches_stat(self, path: str) -> bool:
        if not self.needs_stat:
            return True
        try:
            file_stat = os.stat(path)
        except OSError:
            return False

        size = file_stat.st_size
        modified = file_stat.st_mtime
        if self.min_size is not None and size < self.min_size:
            return False
        if self.max_size is not None and size > self.max_size:
            return False
        if self._after is not None and modified < self._after:
            return False
        if self._before is not None and modified > self._before:
            return False
        return True
