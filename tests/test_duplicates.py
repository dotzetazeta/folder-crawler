from __future__ import annotations

from pathlib import Path

import pytest

from crawler import DuplicateGroup
from crawler import find_duplicate_groups
from crawler._duplicates import HEAD_HASH_BYTES
from crawler._duplicates import redundant_files


def test_large_files_differing_after_the_head_are_not_duplicates(
    tmp_path: Path,
) -> None:
    head = b"x" * HEAD_HASH_BYTES
    first = tmp_path / "first.bin"
    second = tmp_path / "second.bin"
    first.write_bytes(head + b"a")
    second.write_bytes(head + b"b")

    assert find_duplicate_groups([first.as_posix(), second.as_posix()]) == []


def test_empty_files_are_ignored(tmp_path: Path) -> None:
    paths = []
    for name in ("one", "two"):
        (tmp_path / name).touch()
        paths.append((tmp_path / name).as_posix())

    assert find_duplicate_groups(paths) == []


def test_grouping_by_name_ignores_case() -> None:
    groups = find_duplicate_groups(["/a/Notes.txt", "/b/notes.TXT", "/c/x"], "name")

    assert groups == [
        DuplicateGroup(
            key="notes.txt", size=None, files=["/a/Notes.txt", "/b/notes.TXT"]
        )
    ]


def test_redundant_files_keeps_the_chosen_survivor() -> None:
    group = DuplicateGroup(key="k", size=1, files=["/a", "/b", "/c"])

    assert redundant_files(group, "first") == ["/b", "/c"]
    assert redundant_files(group, "last") == ["/a", "/b"]


def test_find_duplicate_groups_rejects_unknown_mode() -> None:
    with pytest.raises(ValueError, match="by must be"):
        # The value is invalid on purpose.
        find_duplicate_groups([], "size")  # type: ignore[arg-type]
