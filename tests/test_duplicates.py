from __future__ import annotations

import logging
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


def test_redundant_files_rejects_an_unknown_keep() -> None:
    group = DuplicateGroup(key="k", size=1, files=["/a", "/b"])

    with pytest.raises(ValueError, match="keep must be one of"):
        redundant_files(group, "middle")  # type: ignore[arg-type]


def test_large_files_with_the_same_head_are_compared_in_full(tmp_path: Path) -> None:
    head = b"x" * HEAD_HASH_BYTES
    same = [tmp_path / "a.bin", tmp_path / "b.bin"]
    for path in same:
        path.write_bytes(head + b"tail")
    different = tmp_path / "c.bin"
    different.write_bytes(head + b"TAIL")

    groups = find_duplicate_groups([p.as_posix() for p in [*same, different]])

    assert [group.files for group in groups] == [[p.as_posix() for p in same]]


def test_unreadable_files_are_left_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    files = [tmp_path / "a.txt", tmp_path / "b.txt"]
    for path in files:
        path.write_text("same", encoding="utf-8")

    def locked(_path: str) -> str:
        raise PermissionError("access denied")

    monkeypatch.setattr("crawler._duplicates.hash_file_head", locked)
    with caplog.at_level(logging.WARNING):
        groups = find_duplicate_groups([p.as_posix() for p in files])

    assert groups == []
    assert "Skipping" in caplog.text
