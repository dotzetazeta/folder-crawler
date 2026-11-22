"""Helpers for presenting values to humans."""

from __future__ import annotations

__all__ = ["human_size"]

_UNITS = ("B", "KB", "MB", "GB", "TB", "PB")


def human_size(num_bytes: float) -> str:
    """Return a byte count as a human-readable string, such as `3.2 MB`."""
    value = float(num_bytes)
    for unit in _UNITS:
        if abs(value) < 1024.0:
            return f"{value:.1f} {unit}"
        value /= 1024.0
    return f"{value:.1f} EB"
