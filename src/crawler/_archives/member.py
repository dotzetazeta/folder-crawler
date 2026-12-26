"""What is known of one file in an archive, before it is read."""

from __future__ import annotations

from dataclasses import dataclass

__all__ = ["LINK_REASON", "ArchiveMember"]

# The `reason` of a member that has no content of its own.
LINK_REASON = "link or special file"


@dataclass(frozen=True)
class ArchiveMember:
    """One file inside an archive.

    `name` is the member name as stored, with `/` separators. `size` is the
    uncompressed size the archive header claims, or `None` when the format does
    not record it (`.gz`). `compressed_size` is `None` when unknown. `readable`
    is false for encrypted members, zip members packed with a compression method
    Python cannot unpack (such as Deflate64), links and special files, which are
    yielded without a reader; `reason` then says why.
    """

    name: str
    size: int | None
    mtime: float
    compressed_size: int | None
    readable: bool = True
    reason: str | None = None
