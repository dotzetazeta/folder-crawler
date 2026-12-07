"""Optional criteria for searching a list of scanned paths."""

from __future__ import annotations

import os
import re
from collections.abc import Iterable
from dataclasses import dataclass
from dataclasses import field
from datetime import datetime

from crawler._categories import CATEGORIES
from crawler._categories import categorize
from crawler._categories import normalize_extensions

__all__ = ["FileFilter", "coerce_datetime", "compile_glob"]

_DRIVE = re.compile(r"^[A-Za-z]:/")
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


def compile_glob(
    pattern: str | None, *, ignore_case: bool = False
) -> re.Pattern[str] | None:
    """Return a regular expression for a `FileFilter.glob` pattern.

    A pattern without `/` matches a whole file name. A pattern with `/` matches
    the end of a posix-style path, starting at a directory boundary, or the
    whole path when it starts with `/` or a drive such as `D:/`. `*` and `?`
    never match `/`, `**` matches anything, and `[...]` is a character class.
    """
    if not pattern:
        return None
    text = pattern.replace("\\", "/")
    pieces: list[str] = []
    index = 0
    while index < len(text):
        character = text[index]
        if text.startswith("**/", index):
            pieces.append("(?:.*/)?")
            index += 3
            continue
        if text.startswith("**", index):
            pieces.append(".*")
            index += 2
            continue
        if character == "*":
            pieces.append("[^/]*")
        elif character == "?":
            pieces.append("[^/]")
        elif character == "[":
            end = text.find("]", index + 2)
            if end == -1:
                pieces.append(re.escape(character))
            else:
                inner = text[index + 1 : end]
                if inner.startswith("!"):
                    inner = "^" + inner[1:]
                pieces.append(f"[{inner}]")
                index = end
        else:
            pieces.append(re.escape(character))
        index += 1
    body = "".join(pieces)
    if "/" not in text or text.startswith("/") or _DRIVE.match(text):
        expression = f"^{body}$"
    else:
        expression = f"(?:^|/){body}$"
    flags = re.IGNORECASE if ignore_case else 0
    return re.compile(expression, flags)


@dataclass
class FileFilter:
    """Search criteria for `Crawler.find`. Every criterion that is set must match.

    A filter with no criteria matches every file.

    - `name`: substring of the file name, case-insensitive.
    - `extensions`: such as `[".py", "md"]`; the leading dot is optional.
    - `category`: one of `CATEGORIES`, such as `"images"`.
    - `glob`: pattern for the file name, such as `"test_*.py"`. A pattern with
      a `/` is matched against the end of the path instead, so `"old/Temp/*"`
      matches the files right in any `old/Temp` directory and `"old/Temp/**"`
      every file below one. `*` and `?` stop at `/`, `**` does not, and a
      pattern that starts with `/` or a drive (`"D:/Backups/**"`) is matched
      against the whole path.
    - `regex`: regular expression searched in the full posix-style path, which
      uses `/` on Windows too.
    - `ignore_case`: match `name`, `glob` and `regex` without regard to case.
      `name` always ignores case.
    - `modified_after`, `modified_before`: a `datetime` or `"YYYY-MM-DD"`.
    - `min_size`, `max_size`: size in bytes.

    `stat` is only called when a size or date criterion is set.
    """

    name: str | None = None
    extensions: Iterable[str] | None = None
    category: str | None = None
    glob: str | None = None
    regex: str | None = None
    ignore_case: bool = False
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
    _glob: re.Pattern[str] | None = field(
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
        flags = re.IGNORECASE if self.ignore_case else 0
        self._pattern = re.compile(self.regex, flags) if self.regex else None
        self._glob = compile_glob(self.glob, ignore_case=self.ignore_case)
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
        if self._glob is not None:
            subject = file_name
            if "/" in (self.glob or "").replace("\\", "/"):
                subject = path
            if not self._glob.search(subject):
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
