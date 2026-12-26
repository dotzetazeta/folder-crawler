"""Limits on what an archive may produce, which stop zip bombs.

The limits are checked against the bytes actually read, never against the sizes an
archive header claims, so a forged header cannot get past them.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from crawler._exceptions import ExtractionLimitError

__all__ = [
    "DEFAULT_EXTRACTION_LIMITS",
    "NO_EXTRACTION_LIMITS",
    "BinaryReader",
    "ExtractionBudget",
    "ExtractionLimits",
    "LimitedReader",
]

_MIB = 1024 * 1024
_GIB = 1024 * _MIB


@dataclass(frozen=True)
class ExtractionLimits:
    """Bounds on what one archive may produce when it is read or extracted.

    `max_total_bytes` caps the uncompressed bytes of the whole archive,
    `max_members` the number of members, and `max_ratio` the ratio of
    uncompressed to compressed bytes. The ratio is only checked once more than
    `ratio_floor_bytes` have been read, because small files legitimately compress
    very well. `None` turns a limit off.
    """

    max_total_bytes: int | None = 16 * _GIB
    max_members: int | None = 100_000
    max_ratio: float | None = 200.0
    ratio_floor_bytes: int = 16 * _MIB


DEFAULT_EXTRACTION_LIMITS = ExtractionLimits()
NO_EXTRACTION_LIMITS = ExtractionLimits(
    max_total_bytes=None, max_members=None, max_ratio=None
)


class BinaryReader(Protocol):
    """A binary stream that can be read and closed."""

    def read(self, size: int = -1, /) -> bytes:
        """Return up to `size` bytes, or all that remain for -1."""
        ...

    def close(self) -> None:
        """Release the stream."""
        ...


class ExtractionBudget:
    """Count the members and bytes read from one archive against its limits."""

    def __init__(
        self,
        limits: ExtractionLimits,
        archive_name: str,
        *,
        compressed_size: int | None = None,
    ) -> None:
        self.limits = limits
        self.archive_name = archive_name
        self.compressed_size = compressed_size
        self.members = 0
        self.total_bytes = 0

    def add_member(self) -> None:
        """Record one more member, raising `ExtractionLimitError` past the limit."""
        self.members += 1
        max_members = self.limits.max_members
        if max_members is not None and self.members > max_members:
            raise ExtractionLimitError(
                f"{self.archive_name}: more than {max_members:,} members"
            )

    def add_bytes(self, count: int) -> None:
        """Record `count` more bytes read, raising past the size or ratio limit."""
        self.total_bytes += count
        max_total = self.limits.max_total_bytes
        if max_total is not None and self.total_bytes > max_total:
            raise ExtractionLimitError(
                f"{self.archive_name}: more than {max_total:,} uncompressed bytes"
            )
        _check_ratio(
            self.limits,
            self.total_bytes,
            self.compressed_size,
            self.archive_name,
        )


class LimitedReader:
    """A read-only binary stream that enforces an `ExtractionBudget`.

    Every read is counted against the budget of the whole archive, and against
    the member's own compression ratio when `compressed_size` is known.
    `bytes_read` is the number of bytes this member produced so far.
    """

    def __init__(
        self,
        reader: BinaryReader,
        budget: ExtractionBudget,
        *,
        member_name: str,
        compressed_size: int | None = None,
    ) -> None:
        self._reader = reader
        self._budget = budget
        self._member_name = member_name
        self._compressed_size = compressed_size
        self.bytes_read = 0

    def read(self, size: int = -1) -> bytes:
        """Return up to `size` bytes, or all that remain for -1."""
        data = self._reader.read(size)
        count = len(data)
        if count:
            self.bytes_read += count
            self._budget.add_bytes(count)
            _check_ratio(
                self._budget.limits,
                self.bytes_read,
                self._compressed_size,
                f"{self._budget.archive_name}!/{self._member_name}",
            )
        return data

    def readable(self) -> bool:
        """Return true, as for every stream that can be read."""
        return True

    def close(self) -> None:
        """Close the stream of this member."""
        self._reader.close()

    def __enter__(self) -> LimitedReader:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()


def _check_ratio(
    limits: ExtractionLimits,
    bytes_read: int,
    compressed_size: int | None,
    label: str,
) -> None:
    max_ratio = limits.max_ratio
    if max_ratio is None or compressed_size is None:
        return
    if bytes_read <= limits.ratio_floor_bytes:
        return
    if bytes_read > max_ratio * max(compressed_size, 1):
        raise ExtractionLimitError(
            f"{label}: compression ratio above {max_ratio:g} to 1"
        )
