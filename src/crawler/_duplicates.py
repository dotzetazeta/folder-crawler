"""Duplicate file detection.

Content comparison narrows the candidates in three steps, from cheap to
expensive, so that most files are never fully read: same size, then same first
64 KiB, then same full-file hash.
"""

from __future__ import annotations

import hashlib
import logging
import os
from collections.abc import Callable
from collections.abc import Hashable
from collections.abc import Iterable
from dataclasses import dataclass
from dataclasses import field
from typing import Literal
from typing import TypeVar
from typing import get_args

from crawler._progress import ProgressMeter

__all__ = [
    "DuplicateBy",
    "DuplicateGroup",
    "KeepWhich",
    "find_duplicate_groups",
    "group_by_content",
    "group_by_name",
    "hash_file",
    "hash_file_head",
    "redundant_files",
]

logger = logging.getLogger(__name__)

DuplicateBy = Literal["content", "name"]
KeepWhich = Literal["first", "last"]

HEAD_HASH_BYTES = 64 * 1024
HASH_CHUNK_BYTES = 1024 * 1024

KeyType = TypeVar("KeyType", bound=Hashable)


@dataclass
class DuplicateGroup:
    """Files that are duplicates of each other.

    `key` is the content digest when grouping by content, or the lowercase file
    name when grouping by name. `size` is the size in bytes shared by the group,
    or `None` when grouping by name.
    """

    key: str
    size: int | None
    files: list[str] = field(default_factory=list)


def hash_file(path: str, chunk_size: int = HASH_CHUNK_BYTES) -> str:
    """Return the BLAKE2b hex digest of a whole file, read in fixed-size chunks."""
    digest = hashlib.blake2b()
    buffer = bytearray(chunk_size)
    view = memoryview(buffer)
    with open(path, "rb", buffering=0) as handle:
        while bytes_read := handle.readinto(buffer):
            digest.update(view[:bytes_read])
    return digest.hexdigest()


def hash_file_head(path: str, num_bytes: int = HEAD_HASH_BYTES) -> str:
    """Return the BLAKE2b hex digest of the first `num_bytes` of a file."""
    with open(path, "rb") as handle:
        return hashlib.blake2b(handle.read(num_bytes)).hexdigest()


def group_by_name(paths: Iterable[str]) -> list[DuplicateGroup]:
    """Group files that share a file name, case-insensitive, whatever their content."""
    buckets: dict[str, list[str]] = {}
    for path in paths:
        buckets.setdefault(os.path.basename(path).lower(), []).append(path)

    groups: list[DuplicateGroup] = []
    for name, files in buckets.items():
        if len(files) > 1:
            groups.append(DuplicateGroup(key=name, size=None, files=files))
    return groups


def group_by_content(
    paths: Iterable[str], *, show_progress: bool = False
) -> list[DuplicateGroup]:
    """Group files with identical content. Empty files are ignored."""
    with ProgressMeter("Reading sizes", enabled=show_progress) as meter:
        by_size = _bucket_by(meter.track(paths), os.path.getsize)

    candidates: list[tuple[int, list[str]]] = []
    for size, same_size in by_size.items():
        if size > 0 and len(same_size) > 1:
            candidates.append((size, same_size))
    candidate_count = sum(len(files) for _, files in candidates)

    groups: list[DuplicateGroup] = []
    with ProgressMeter(
        "Hashing", total=candidate_count, enabled=show_progress
    ) as meter:
        for size, same_size in candidates:
            groups.extend(_confirm_same_size(size, same_size))
            meter.advance(len(same_size))
    return groups


def find_duplicate_groups(
    paths: Iterable[str],
    by: DuplicateBy = "content",
    *,
    show_progress: bool = False,
) -> list[DuplicateGroup]:
    """Return the groups of duplicates among `paths`, by `"content"` or `"name"`."""
    if by == "content":
        return group_by_content(paths, show_progress=show_progress)
    if by == "name":
        return group_by_name(paths)
    raise ValueError(f"by must be one of {get_args(DuplicateBy)}, got {by!r}")


def redundant_files(group: DuplicateGroup, keep: KeepWhich = "first") -> list[str]:
    """Return the files of `group` that can go once one survivor is kept.

    The survivor is the first or the last file of the group, as `keep` says.
    """
    if keep not in get_args(KeepWhich):
        raise ValueError(f"keep must be one of {get_args(KeepWhich)}, got {keep!r}")
    survivor = group.files[0] if keep == "first" else group.files[-1]
    return [path for path in group.files if path != survivor]


def _confirm_same_size(size: int, same_size: list[str]) -> list[DuplicateGroup]:
    groups: list[DuplicateGroup] = []
    for head_digest, same_head in _bucket_by(same_size, hash_file_head).items():
        if len(same_head) < 2:
            continue
        if size <= HEAD_HASH_BYTES:
            # The head hash already covered the whole file.
            groups.append(DuplicateGroup(key=head_digest, size=size, files=same_head))
            continue
        for digest, identical in _bucket_by(same_head, hash_file).items():
            if len(identical) > 1:
                groups.append(DuplicateGroup(key=digest, size=size, files=identical))
    return groups


def _bucket_by(
    paths: Iterable[str], key_function: Callable[[str], KeyType]
) -> dict[KeyType, list[str]]:
    """Group paths by `key_function(path)`, logging and leaving out unreadable files."""
    buckets: dict[KeyType, list[str]] = {}
    for path in paths:
        try:
            key = key_function(path)
        except OSError as exc:
            logger.warning("Skipping %s (%s)", path, exc)
            continue
        buckets.setdefault(key, []).append(path)
    return buckets
