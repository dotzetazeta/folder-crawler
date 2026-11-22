"""Conversion between snake_case, camelCase and PascalCase names.

Words are recognized at underscores, hyphens, whitespace and case changes, and
acronyms stay together: `HTTPResponseCode` becomes `http_response_code`. Leading
and trailing underscores are kept, so `_private_name` becomes `_privateName`.
"""

from __future__ import annotations

import re
from typing import Literal
from typing import get_args

__all__ = [
    "NAME_CASE_CHOICES",
    "NameCase",
    "camel_to_snake",
    "convert_case",
    "snake_to_camel",
    "split_words",
]

NameCase = Literal["snake", "camel", "pascal"]

NAME_CASE_CHOICES: tuple[str, ...] = get_args(NameCase)

_SEPARATORS = re.compile(r"[_\-\s]+")
# An acronym followed by a capitalized word, as in "HTTPResponse".
_ACRONYM_BOUNDARY = re.compile(r"([A-Z]+)([A-Z][a-z])")
# A lowercase letter or digit followed by an uppercase letter, as in "userId".
_CAMEL_BOUNDARY = re.compile(r"([a-z0-9])([A-Z])")


def split_words(text: str) -> list[str]:
    """Return the lowercase words of `text`, ignoring edge underscores."""
    _, core, _ = _split_edges(text)
    spaced = _ACRONYM_BOUNDARY.sub(r"\1 \2", core)
    spaced = _CAMEL_BOUNDARY.sub(r"\1 \2", spaced)
    return [word.lower() for word in _SEPARATORS.split(spaced) if word]


def camel_to_snake(text: str) -> str:
    """Return `text` in snake_case, such as `user_id` for `userId`."""
    return convert_case(text, "snake")


def snake_to_camel(text: str, *, upper_first: bool = False) -> str:
    """Return `text` in camelCase, or in PascalCase when `upper_first` is true."""
    return convert_case(text, "pascal" if upper_first else "camel")


def convert_case(text: str, case: NameCase) -> str:
    """Return `text` in the `"snake"`, `"camel"` or `"pascal"` case."""
    if case not in NAME_CASE_CHOICES:
        raise ValueError(f"case must be one of {NAME_CASE_CHOICES}, got {case!r}")

    leading, _, trailing = _split_edges(text)
    words = split_words(text)
    if not words:
        return text

    if case == "snake":
        joined = "_".join(words)
    else:
        capitalized = [word.capitalize() for word in words]
        if case == "camel":
            capitalized[0] = words[0]
        joined = "".join(capitalized)
    return f"{leading}{joined}{trailing}"


def _split_edges(text: str) -> tuple[str, str, str]:
    """Return the leading underscores, the core and the trailing underscores."""
    core = text.strip("_")
    if not core:
        return text, "", ""
    leading = text[: len(text) - len(text.lstrip("_"))]
    trailing = text[len(text.rstrip("_")) :]
    return leading, core, trailing
