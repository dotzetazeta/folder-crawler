"""Patterns such as `{modified:%Y/%m}` that build folder and file names.

`Crawler.move` and `Crawler.copy` use them for subfolders, `Crawler.rename` for names.
"""

from __future__ import annotations

import os
import posixpath
from collections.abc import Mapping
from datetime import datetime
from string import Formatter

from crawler._common.categories import categorize
from crawler._common.inputs import check_choice
from crawler._common.names import split_extension

__all__ = ["PATTERN_FIELDS", "NamePattern"]

PATTERN_FIELDS = (
    "name",
    "extension",
    "folder",
    "category",
    "modified",
    "taken",
    "number",
)

# What stands in for the date of a photo that has none.
_UNDATED = "undated"
_DEFAULT_DATE_FORMAT = "%Y-%m-%d"
# Characters that a date format could bring in and Windows refuses in names.
_FORBIDDEN_IN_DATES = frozenset('<>:"|?*')

_Value = str | int | datetime | None


class NamePattern:
    """A pattern with fields in braces, checked before any file is touched.

    `{name}` is the file name without its extension, `{extension}` the extension with
    its dot, `{folder}` the folder below the root, `{category}` such as `images`,
    `{modified}` and `{taken}` are dates, and `{number}` counts the files from 1.
    """

    def __init__(self, text: str) -> None:
        self.text = text
        self.fields: set[str] = set()
        try:
            self._parts = list(Formatter().parse(text))
        except ValueError as exc:
            raise ValueError(f"Not a pattern: {text!r} ({exc})") from exc
        for _, field, spec, conversion in self._parts:
            if field is None:
                continue
            check_choice(f"The field in {text!r}", field, PATTERN_FIELDS)
            if conversion or "{" in (spec or ""):
                raise ValueError(f"Not a pattern: {text!r}")
            self.fields.add(field)
        self._fill(_EXAMPLE)

    def fill(
        self, path: str, *, folder: str = "", number: int = 1, taken: datetime | None
    ) -> str:
        """Return the text of the pattern for the file `path`."""
        name, extension = split_extension(posixpath.basename(path))
        values: dict[str, _Value] = {
            "name": name,
            "extension": extension,
            "folder": folder,
            "category": categorize(path),
            "taken": taken,
            "number": number,
        }
        if "modified" in self.fields:
            values["modified"] = datetime.fromtimestamp(os.path.getmtime(path))
        return self._fill(values)

    def _fill(self, values: Mapping[str, _Value]) -> str:
        pieces: list[str] = []
        for literal, field, spec, _ in self._parts:
            pieces.append(literal)
            if field is not None:
                pieces.append(self._format(field, values[field], spec or ""))
        return "".join(pieces)

    def _format(self, field: str, value: _Value, spec: str) -> str:
        if value is None:
            return _UNDATED
        if isinstance(value, datetime):
            spec = spec or _DEFAULT_DATE_FORMAT
        try:
            text = format(value, spec)
        except ValueError as exc:
            raise ValueError(f"Not a format for {field}: {spec!r} ({exc})") from exc
        if isinstance(value, datetime) and _FORBIDDEN_IN_DATES.intersection(text):
            raise ValueError(f"Not a format for {field}, names have no colon: {spec!r}")
        return text


_EXAMPLE: dict[str, _Value] = {
    "name": "name",
    "extension": ".txt",
    "folder": "folder",
    "category": "documents",
    "modified": datetime(2024, 3, 1, 12, 30),
    "taken": datetime(2024, 3, 1, 12, 30),
    "number": 1,
}
