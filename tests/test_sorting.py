from __future__ import annotations

import os
from pathlib import Path

import pytest

from crawler import sort_paths


def test_sort_by_name_ignores_case() -> None:
    assert sort_paths(["/x/b.txt", "/y/A.txt"]) == ["/y/A.txt", "/x/b.txt"]


def test_sort_by_type_groups_extensions() -> None:
    paths = ["/a.py", "/b.md", "/c.py"]

    assert sort_paths(paths, "type") == ["/b.md", "/a.py", "/c.py"]


def test_sort_by_size_descending(tmp_path: Path) -> None:
    small = tmp_path / "small"
    large = tmp_path / "large"
    small.write_bytes(b"1")
    large.write_bytes(b"123")

    ordered = sort_paths([small.as_posix(), large.as_posix()], "size", "desc")

    assert ordered == [large.as_posix(), small.as_posix()]


def test_sort_by_date(tmp_path: Path) -> None:
    old = tmp_path / "old"
    new = tmp_path / "new"
    for index, path in enumerate((old, new)):
        path.write_bytes(b"")
        os.utime(path, (1_000_000 + index, 1_000_000 + index))

    assert sort_paths([new.as_posix(), old.as_posix()], "date") == [
        old.as_posix(),
        new.as_posix(),
    ]


def test_sort_rejects_unknown_order() -> None:
    with pytest.raises(ValueError, match="sort_order"):
        # The value is invalid on purpose.
        sort_paths([], "name", "up")  # type: ignore[arg-type]
