"""The criteria of a search, and the order in which they are checked.

Cheap criteria go first: the name costs nothing, size and date one `stat` call, text
means reading the file, and properties go to ExifTool. Each group only sees the files
that the one before let through.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterable
from collections.abc import Mapping
from dataclasses import dataclass
from dataclasses import field
from datetime import date
from datetime import datetime
from datetime import time
from datetime import timedelta
from fnmatch import translate

from crawler._common.categories import CATEGORIES
from crawler._common.categories import categorize
from crawler._common.categories import has_extension
from crawler._common.categories import normalize_extensions
from crawler._common.inputs import check_choice
from crawler._common.inputs import name_list
from crawler._common.progress import ProgressMeter
from crawler._common.sizes import parse_size
from crawler._find.content import file_contains
from crawler._find.properties import PropertyValue
from crawler._find.properties import find_property
from crawler._find.properties import read_property_table

__all__ = ["Criteria", "coerce_datetime", "compile_glob", "compile_regex", "search"]

_DRIVE = re.compile(r"^[A-Za-z]:/")
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
# The parts of a file name pattern: `**/`, `**`, `*`, `?` and a class such as `[a-z]`.
_GLOB_TOKEN = re.compile(r"\*\*/|\*\*|\*|\?|\[.[^\]]*\]")
_GLOB_EXPRESSIONS = {"**/": "(?:.*/)?", "**": ".*", "*": "[^/]*", "?": "[^/]"}


@dataclass(frozen=True)
class Criteria:
    """What `Crawler.find` looks for. Every criterion that is set must match."""

    pattern: str | None = None
    name: str | None = None
    extensions: str | Iterable[str] | None = None
    category: str | Iterable[str] | None = None
    regex: str | None = None
    ignore_case: bool = False
    min_size: int | str | None = None
    max_size: int | str | None = None
    modified_after: date | str | None = None
    modified_before: date | str | None = None
    contains: str | None = None
    properties: Mapping[str, object] | None = None

    _path_checks: PathChecks = field(init=False, repr=False)
    _stat_checks: StatChecks = field(init=False, repr=False)

    def __post_init__(self) -> None:
        for argument in ("pattern", "name", "regex", "contains"):
            if getattr(self, argument) == "":
                raise ValueError(f"{argument} is empty; leave it out to match any file")
        path_checks = PathChecks(
            name=self.name.lower() if self.name else None,
            extensions=normalize_extensions(self.extensions),
            categories=_known_categories(self.category),
            glob=None,
            glob_on_path=False,
            regex=None,
        )
        if self.pattern is not None:
            text = self.pattern.replace("\\", "/")
            path_checks.glob = compile_glob(text, ignore_case=self.ignore_case)
            path_checks.glob_on_path = "/" in text
        if self.regex is not None:
            path_checks.regex = compile_regex(self.regex, ignore_case=self.ignore_case)
        # A frozen dataclass sets its derived fields through object.__setattr__.
        object.__setattr__(self, "_path_checks", path_checks)
        object.__setattr__(self, "_stat_checks", self._make_stat_checks())

    @property
    def needs_stat(self) -> bool:
        """Return whether a size or date criterion is set."""
        return self._stat_checks != StatChecks()

    def matches_path(self, path: str) -> bool:
        """Return whether the name, category and patterns fit the posix-style `path`."""
        return self._path_checks.match(path)

    def matches_stat(self, size: int | None, modified: float) -> bool:
        """Return whether the size and the modification time fit.

        An unknown size only fits when no size was asked for.
        """
        return self._stat_checks.match(size, modified)

    def _make_stat_checks(self) -> StatChecks:
        checks = StatChecks()
        if self.min_size is not None:
            checks.min_size = parse_size(self.min_size, argument="min_size")
        if self.max_size is not None:
            checks.max_size = parse_size(self.max_size, argument="max_size")
        after = coerce_datetime(self.modified_after)
        before = coerce_datetime(self.modified_before, end_of_day=True)
        if after is not None:
            checks.after = after.timestamp()
        if before is not None:
            checks.before = before.timestamp()
        return checks


@dataclass
class PathChecks:
    """The criteria that only need the path, ready for comparison."""

    name: str | None
    extensions: frozenset[str] | None
    categories: frozenset[str] | None
    glob: re.Pattern[str] | None
    glob_on_path: bool
    regex: re.Pattern[str] | None

    def match(self, path: str) -> bool:
        """Return whether `path` fits every criterion."""
        file_name = os.path.basename(path)
        if self.name is not None and self.name not in file_name.lower():
            return False
        if self.extensions is not None and not has_extension(
            file_name, self.extensions
        ):
            return False
        if self.categories is not None and categorize(path) not in self.categories:
            return False
        return self._match_patterns(path, file_name)

    def _match_patterns(self, path: str, file_name: str) -> bool:
        if self.glob is not None:
            subject = path if self.glob_on_path else file_name
            if not self.glob.search(subject):
                return False
        return self.regex is None or self.regex.search(path) is not None


@dataclass
class StatChecks:
    """The size in bytes and the time stamps a file must lie between."""

    min_size: int | None = None
    max_size: int | None = None
    after: float | None = None
    before: float | None = None

    def match(self, size: int | None, modified: float) -> bool:
        """Return whether `size` and `modified` lie within the limits."""
        if self.after is not None and modified < self.after:
            return False
        if self.before is not None and modified > self.before:
            return False
        if self.min_size is None and self.max_size is None:
            return True
        if size is None:
            return False
        if self.min_size is not None and size < self.min_size:
            return False
        return self.max_size is None or size <= self.max_size


def search(
    paths: Iterable[str], criteria: Criteria, *, show_progress: bool = False
) -> list[str]:
    """Return the files among `paths` that match `criteria`, in the same order."""
    found = [path for path in paths if criteria.matches_path(path)]
    if criteria.needs_stat:
        with ProgressMeter(
            "Filtering", total=len(found), enabled=show_progress
        ) as meter:
            found = [path for path in meter.track(found) if _fits_stat(path, criteria)]
    if criteria.contains is not None:
        text = criteria.contains
        with ProgressMeter("Reading", total=len(found), enabled=show_progress) as meter:
            found = [path for path in meter.track(found) if file_contains(path, text)]
    if criteria.properties is not None:
        found = _with_properties(found, criteria.properties, show_progress)
    return found


def coerce_datetime(
    value: date | str | None, *, end_of_day: bool = False
) -> datetime | None:
    """Return `value` as a `datetime`, parsing `YYYY-MM-DD` with an optional time.

    A day without a time means its start, or its last moment with `end_of_day`.
    """
    if value is None or isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return _day_edge(value, end_of_day=end_of_day)
    try:
        if _DAY.fullmatch(value):
            return _day_edge(date.fromisoformat(value), end_of_day=end_of_day)
        return datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"Unrecognized date {value!r}, use YYYY-MM-DD") from exc


def compile_regex(pattern: str, *, ignore_case: bool = False) -> re.Pattern[str]:
    """Return the compiled `pattern`, raising `ValueError` when it is not valid."""
    try:
        return re.compile(pattern, re.IGNORECASE if ignore_case else 0)
    except re.error as exc:
        raise ValueError(f"Not a regular expression: {pattern!r} ({exc})") from exc


def compile_glob(pattern: str, *, ignore_case: bool = False) -> re.Pattern[str]:
    """Return a regular expression for a file name pattern such as `*.pdf`.

    A pattern without `/` matches a whole file name. A pattern with `/` matches
    the end of a posix-style path, starting at a directory boundary, or the
    whole path when it starts with `/` or a drive such as `D:/`. `*` and `?`
    never match `/`, `**` matches anything, and `[...]` is a character class.
    """
    pieces: list[str] = []
    position = 0
    for token in _GLOB_TOKEN.finditer(pattern):
        pieces.append(re.escape(pattern[position : token.start()]))
        pieces.append(_glob_expression(token.group()))
        position = token.end()
    pieces.append(re.escape(pattern[position:]))

    is_whole = "/" not in pattern or pattern.startswith("/") or _DRIVE.match(pattern)
    start = "^" if is_whole else "(?:^|/)"
    expression = f"{start}{''.join(pieces)}$"
    try:
        return re.compile(expression, re.IGNORECASE if ignore_case else 0)
    except re.error as exc:
        raise ValueError(f"Not a file name pattern: {pattern!r} ({exc})") from exc


def _glob_expression(token: str) -> str:
    known = _GLOB_EXPRESSIONS.get(token)
    if known is not None:
        return known
    if token.startswith("[!"):
        return f"[^{token[2:]}"
    return token


def _day_edge(day: date, *, end_of_day: bool) -> datetime:
    start = datetime.combine(day, time.min)
    if end_of_day:
        return start + timedelta(days=1, microseconds=-1)
    return start


def _known_categories(category: str | Iterable[str] | None) -> frozenset[str] | None:
    if category is None:
        return None
    names = name_list(category)
    if not names:
        raise ValueError("category is empty; leave it out to match every file")
    for name in names:
        check_choice("category", name, CATEGORIES)
    return frozenset(names)


def _fits_stat(path: str, criteria: Criteria) -> bool:
    try:
        file_stat = os.stat(path)
    except OSError:
        return False
    return criteria.matches_stat(file_stat.st_size, file_stat.st_mtime)


def _with_properties(
    paths: list[str], wanted: Mapping[str, object], show_progress: bool
) -> list[str]:
    """Return the paths whose properties match every pattern of `wanted`."""
    if not wanted:
        raise ValueError("properties is empty; leave it out to match every file")
    patterns = {
        name: re.compile(translate(str(value)), re.IGNORECASE)
        for name, value in wanted.items()
    }
    table = read_property_table(paths, list(patterns), show_progress=show_progress)
    found: list[str] = []
    for path in paths:
        if _fits_properties(table.get(path, {}), patterns):
            found.append(path)
    return found


def _fits_properties(
    properties: Mapping[str, PropertyValue], patterns: Mapping[str, re.Pattern[str]]
) -> bool:
    for name, pattern in patterns.items():
        value = find_property(properties, name)
        if value is None or not _fits_value(value, pattern):
            return False
    return True


def _fits_value(value: PropertyValue, pattern: re.Pattern[str]) -> bool:
    """Return whether the value fits, or one of its items when it is a list."""
    items = value if isinstance(value, list) else [value]
    for item in items:
        if pattern.match(str(item)):
            return True
    return False
