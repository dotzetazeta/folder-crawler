"""Sorting of paths by name, type (extension), modification time or size."""

from __future__ import annotations

import os
import stat
from collections.abc import Callable
from collections.abc import Iterable
from typing import Literal
from typing import get_args

__all__ = [
    "SORT_BY_CHOICES",
    "SORT_ORDER_CHOICES",
    "SortBy",
    "SortOrder",
    "make_sort_key",
    "sort_paths",
    "validate_sort_options",
]

SortBy = Literal["name", "type", "date", "size"]
SortOrder = Literal["asc", "desc"]
# Every key ends with the path, so that equal values sort the same on every system
# instead of in the order the file system lists them.
SortValue = tuple[str, str] | tuple[str, str, str] | tuple[float, str]

SORT_BY_CHOICES: tuple[str, ...] = get_args(SortBy)
SORT_ORDER_CHOICES: tuple[str, ...] = get_args(SortOrder)


def _name_key(path: str) -> tuple[str, str]:
    return os.path.basename(path).lower(), path


def _type_key(path: str) -> tuple[str, str, str]:
    name = os.path.basename(path).lower()
    return os.path.splitext(name)[1], name, path


def _date_key(path: str) -> tuple[float, str]:
    try:
        return os.stat(path).st_mtime, path
    except OSError:
        return 0.0, path


def _size_key(path: str) -> tuple[float, str]:
    try:
        file_stat = os.stat(path)
    except OSError:
        return 0, path
    if not stat.S_ISREG(file_stat.st_mode):
        return 0, path
    return file_stat.st_size, path


_SORT_KEYS: dict[str, Callable[[str], SortValue]] = {
    "name": _name_key,
    "type": _type_key,
    "date": _date_key,
    "size": _size_key,
}


def validate_sort_options(sort_by: str, sort_order: str) -> None:
    """Raise `ValueError` for values outside `SortBy` and `SortOrder`."""
    if sort_by not in SORT_BY_CHOICES:
        raise ValueError(
            f"Unknown sort_by {sort_by!r}, expected one of {SORT_BY_CHOICES}"
        )
    if sort_order not in SORT_ORDER_CHOICES:
        raise ValueError(
            f"Unknown sort_order {sort_order!r}, expected one of {SORT_ORDER_CHOICES}"
        )


def make_sort_key(sort_by: SortBy) -> Callable[[str], SortValue]:
    """Return a key function that maps a path to its sort value."""
    validate_sort_options(sort_by, "asc")
    return _SORT_KEYS[sort_by]


def sort_paths(
    paths: Iterable[str], sort_by: SortBy = "name", sort_order: SortOrder = "asc"
) -> list[str]:
    """Return `paths` sorted by `sort_by`, calling `stat` at most once per path."""
    validate_sort_options(sort_by, sort_order)
    is_descending = sort_order == "desc"
    return sorted(paths, key=_SORT_KEYS[sort_by], reverse=is_descending)
