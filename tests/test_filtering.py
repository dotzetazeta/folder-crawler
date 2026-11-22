from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

import pytest

from crawler import FileFilter


def test_empty_filter_matches_everything() -> None:
    file_filter = FileFilter()

    assert file_filter.matches("/any/path.bin")
    assert not file_filter.needs_stat


def test_filter_matches_extensions_without_leading_dot() -> None:
    file_filter = FileFilter(extensions=["PY", ".md"])

    assert file_filter.matches("/a/b.py")
    assert file_filter.matches("/a/README.MD")
    assert not file_filter.matches("/a/b.txt")


def test_filter_combines_criteria() -> None:
    file_filter = FileFilter(category="images", glob="IMG_*", regex=r"/2023/")

    assert file_filter.matches("/photos/2023/IMG_1.jpg")
    assert not file_filter.matches("/photos/2024/IMG_1.jpg")
    assert not file_filter.matches("/photos/2023/IMG_1.txt")


def test_filter_rejects_unknown_category() -> None:
    with pytest.raises(ValueError, match="category"):
        FileFilter(category="pictures")


def test_filter_rejects_unknown_date_format() -> None:
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        FileFilter(modified_after="01/02/2024")


def test_filter_checks_size_and_date(tmp_path: Path) -> None:
    path = tmp_path / "file.txt"
    path.write_text("12345", encoding="utf-8")
    timestamp = datetime(2024, 6, 1).timestamp()
    os.utime(path, (timestamp, timestamp))

    assert FileFilter(min_size=5, modified_after="2024-01-01").matches(str(path))
    assert not FileFilter(max_size=4).matches(str(path))
    assert not FileFilter(modified_before="2024-01-01").matches(str(path))
