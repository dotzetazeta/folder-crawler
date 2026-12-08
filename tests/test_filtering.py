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


def test_glob_with_a_slash_matches_the_end_of_the_path() -> None:
    right_in = FileFilter(glob="old/Temp/*")
    below = FileFilter(glob="old/Temp/**")
    assert right_in.matches("D:/Backups/old/Temp/a.txt")
    assert not right_in.matches("D:/Backups/old/Temp/sub/b.txt")
    assert below.matches("D:/Backups/old/Temp/sub/b.txt")
    assert not below.matches("D:/Backups/bold/Temp/a.txt")
    assert not below.matches("D:/Backups/old/Temp2/a.txt")


def test_glob_with_double_star_directories_and_drives() -> None:
    logs = FileFilter(glob="**/logs/*.log")
    assert logs.matches("/data/app/logs/x.log")
    assert logs.matches("/logs/x.log")
    assert not logs.matches("/data/app/logs/x.txt")
    anchored = FileFilter(glob="D:/Backups/*/a.txt")
    assert anchored.matches("D:/Backups/old/a.txt")
    assert not anchored.matches("E:/D:/Backups/old/a.txt")
    assert not anchored.matches("D:/Backups/old/deeper/a.txt")


def test_glob_classes_and_backslashes() -> None:
    assert FileFilter(glob="IMG_[0-9]*.jpg").matches("/p/IMG_1.jpg")
    assert not FileFilter(glob="IMG_[!0-9]*.jpg").matches("/p/IMG_1.jpg")
    assert FileFilter(glob="old\\Temp\\*").matches("D:/old/Temp/a.txt")


def test_ignore_case_applies_to_glob_and_regex() -> None:
    assert not FileFilter(glob="old/temp/*").matches("D:/old/Temp/a.txt")
    assert FileFilter(glob="old/temp/*", ignore_case=True).matches("D:/old/Temp/a.txt")
    assert FileFilter(glob="*.JPG", ignore_case=True).matches("/p/a.jpg")
    assert FileFilter(regex="/OLD/temp/", ignore_case=True).matches("D:/old/Temp/a")


def test_glob_question_mark_and_an_unclosed_bracket() -> None:
    one_letter = FileFilter(glob="?.txt")
    bracket = FileFilter(glob="[draft.txt")

    assert one_letter.matches("/docs/a.txt")
    assert not one_letter.matches("/docs/ab.txt")
    assert bracket.matches("/docs/[draft.txt")


def test_size_and_date_filters_leave_out_a_missing_file(tmp_path: Path) -> None:
    missing = (tmp_path / "gone.txt").as_posix()

    assert not FileFilter(min_size=1).matches(missing)


def test_max_size_and_modified_after(tmp_path: Path) -> None:
    path = tmp_path / "a.txt"
    path.write_text("12345", encoding="utf-8")

    assert not FileFilter(max_size=4).matches(path.as_posix())
    assert not FileFilter(modified_after="2999-01-01").matches(path.as_posix())
    assert FileFilter(modified_before="2999-01-01").matches(path.as_posix())
