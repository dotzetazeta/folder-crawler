"""Sizes as text for humans, and back."""

from __future__ import annotations

import re

__all__ = ["human_size", "parse_size"]

_UNITS = ("B", "KB", "MB", "GB", "TB", "PB")
_SIZE = re.compile(r"(\d+(?:\.\d+)?)\s*([KMGTP]?)(?:I?B)?", re.IGNORECASE)


def human_size(num_bytes: float) -> str:
    """Return a byte count as a human-readable string, such as `3.2 MB`."""
    value = float(num_bytes)
    for unit in _UNITS:
        if abs(value) < 1024.0:
            return f"{value:.1f} {unit}"
        value /= 1024.0
    return f"{value:.1f} EB"


def parse_size(value: int | str, *, argument: str = "size") -> int:
    """Return the number of bytes in a size such as `"10 MB"`, `"1.5g"` or `2048`.

    A kilobyte has 1024 bytes, as in `human_size` and in Windows Explorer.
    """
    if isinstance(value, int):
        if value < 0:
            raise ValueError(f"{argument} is negative: {value}")
        return value
    match = _SIZE.fullmatch(value.strip())
    if match is None:
        raise ValueError(
            f"{argument} must be a number of bytes or a size such as '10 MB' "
            f"(KB, MB, GB, TB, PB), not {value!r}"
        )
    exponent = " KMGTP".index(match[2].upper() or " ")
    return int(float(match[1]) * 1024**exponent)
