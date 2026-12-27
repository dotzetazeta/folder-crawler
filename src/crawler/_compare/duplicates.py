"""Duplicate file detection.

Content comparison narrows the candidates in three steps, from cheap to
expensive, so that most files are never fully read: same size, then same first
64 KiB, then same full-file hash.
"""

from __future__ import annotations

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

from crawler._common.inputs import check_choice
from crawler._common.progress import ProgressMeter
from crawler._compare.hashing import HEAD_HASH_BYTES
from crawler._compare.hashing import hash_file
from crawler._compare.hashing import hash_file_head

__all__ = [
    "DuplicateBy",
    "DuplicateGroup",
    "Keep",
    "find_duplicate_groups",
    "group_by_content",
    "group_by_name",
]

logger = logging.getLogger(__name__)

DuplicateBy = Literal["content", "name"]
Keep = Literal["oldest", "newest", "first", "last"]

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

    @property
    def wasted(self) -> int:
        """Return the bytes that all copies but one take up, or 0 by name."""
        return (self.size or 0) * (len(self.files) - 1)

    def extras(self, keep: Keep = "oldest") -> list[str]:
        """Return the files that can go when one of the group is kept.

        `keep` is `"oldest"` or `"newest"` by modification time, or the `"first"` or
        `"last"` in the order of `files`. Among files of the same age the first is kept.
        """
        check_choice("keep", keep, get_args(Keep))
        if keep == "last":
            survivor = self.files[-1]
        elif keep == "oldest":
            survivor = min(self.files, key=os.path.getmtime)
        elif keep == "newest":
            survivor = max(self.files, key=os.path.getmtime)
        else:
            survivor = self.files[0]
        return [path for path in self.files if path != survivor]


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
    """Group files with identical content.

    Empty files are ignored, and so are further names of one file: symbolic links,
    hard links and paths through a linked directory. Deleting such a "copy" could
    delete the only file there is.
    """
    seen: set[tuple[int, int]] = set()

    def size_of_new_file(path: str) -> int:
        if os.path.islink(path):
            return 0
        file_stat = os.stat(path)
        identity = (file_stat.st_dev, file_stat.st_ino)
        if identity in seen:
            return 0
        seen.add(identity)
        return file_stat.st_size

    with ProgressMeter("Reading sizes", enabled=show_progress) as meter:
        by_size = _bucket_by(meter.track(paths), size_of_new_file)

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
    check_choice("by", by, get_args(DuplicateBy))
    if by == "name":
        return group_by_name(paths)
    return group_by_content(paths, show_progress=show_progress)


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
