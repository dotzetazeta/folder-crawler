"""Checks of the values that callers pass in."""

from __future__ import annotations

import os
from collections.abc import Iterable

from crawler._common.paths import normalize_path

__all__ = ["PathInput", "check_choice", "name_list", "path_list"]

PathInput = str | os.PathLike[str]


def path_list(paths: Iterable[PathInput], *, argument: str = "files") -> list[str]:
    """Return `paths` as absolute posix-style paths, each of them once.

    One path instead of a list is an error. A string would be read letter by letter,
    and the letter `.` is the current directory.
    """
    if isinstance(paths, (str, os.PathLike)):
        name = os.fspath(paths)
        raise TypeError(f"{argument} must be a list of paths; write [{name!r}]")
    normalized: dict[str, None] = {}
    for path in paths:
        if not os.fspath(path):
            # abspath("") is the current directory, which nobody meant.
            raise ValueError(f"Empty path in {argument}")
        normalized[normalize_path(path)] = None
    return list(normalized)


def name_list(names: str | Iterable[str]) -> list[str]:
    """Return `names` as a list, reading a string as one name."""
    if isinstance(names, str):
        return [names]
    return list(names)


def check_choice(argument: str, value: object, choices: tuple[str, ...]) -> None:
    """Raise `ValueError` naming the `choices` when `value` is none of them."""
    if value not in choices:
        accepted = ", ".join(repr(choice) for choice in choices)
        raise ValueError(f"{argument} must be one of {accepted}, not {value!r}")
