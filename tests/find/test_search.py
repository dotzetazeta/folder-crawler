from __future__ import annotations

import os
from datetime import date
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from crawler import Crawler
from crawler._find.search import Criteria
from crawler.tools import parse_size


def test_empty_filter_matches_everything() -> None:
    criteria = Criteria()

    assert criteria.matches_path("/any/path.bin")
    assert not criteria.needs_stat


def test_filter_matches_extensions_without_leading_dot() -> None:
    criteria = Criteria(extensions=["PY", ".md"])

    assert criteria.matches_path("/a/b.py")
    assert criteria.matches_path("/a/README.MD")
    assert not criteria.matches_path("/a/b.txt")


def test_filter_combines_criteria() -> None:
    criteria = Criteria(category="images", pattern="IMG_*", regex=r"/2023/")

    assert criteria.matches_path("/photos/2023/IMG_1.jpg")
    assert not criteria.matches_path("/photos/2024/IMG_1.jpg")
    assert not criteria.matches_path("/photos/2023/IMG_1.txt")


def test_filter_rejects_unknown_category() -> None:
    with pytest.raises(ValueError, match="category"):
        Criteria(category="pictures")


def test_filter_rejects_unknown_date_format() -> None:
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        Criteria(modified_after="01/02/2024")


def test_glob_with_a_slash_matches_the_end_of_the_path() -> None:
    right_in = Criteria(pattern="old/Temp/*")
    below = Criteria(pattern="old/Temp/**")
    assert right_in.matches_path("D:/Backups/old/Temp/a.txt")
    assert not right_in.matches_path("D:/Backups/old/Temp/sub/b.txt")
    assert below.matches_path("D:/Backups/old/Temp/sub/b.txt")
    assert not below.matches_path("D:/Backups/bold/Temp/a.txt")
    assert not below.matches_path("D:/Backups/old/Temp2/a.txt")


def test_glob_with_double_star_directories_and_drives() -> None:
    logs = Criteria(pattern="**/logs/*.log")
    assert logs.matches_path("/data/app/logs/x.log")
    assert logs.matches_path("/logs/x.log")
    assert not logs.matches_path("/data/app/logs/x.txt")
    anchored = Criteria(pattern="D:/Backups/*/a.txt")
    assert anchored.matches_path("D:/Backups/old/a.txt")
    assert not anchored.matches_path("E:/D:/Backups/old/a.txt")
    assert not anchored.matches_path("D:/Backups/old/deeper/a.txt")


def test_glob_classes_and_backslashes() -> None:
    assert Criteria(pattern="IMG_[0-9]*.jpg").matches_path("/p/IMG_1.jpg")
    assert not Criteria(pattern="IMG_[!0-9]*.jpg").matches_path("/p/IMG_1.jpg")
    assert Criteria(pattern="old\\Temp\\*").matches_path("D:/old/Temp/a.txt")


def test_ignore_case_applies_to_glob_and_regex() -> None:
    assert not Criteria(pattern="old/temp/*").matches_path("D:/old/Temp/a.txt")
    assert Criteria(pattern="old/temp/*", ignore_case=True).matches_path(
        "D:/old/Temp/a.txt"
    )
    assert Criteria(pattern="*.JPG", ignore_case=True).matches_path("/p/a.jpg")
    assert Criteria(regex="/OLD/temp/", ignore_case=True).matches_path("D:/old/Temp/a")


def test_glob_question_mark_and_an_unclosed_bracket() -> None:
    one_letter = Criteria(pattern="?.txt")
    bracket = Criteria(pattern="[draft.txt")

    assert one_letter.matches_path("/docs/a.txt")
    assert not one_letter.matches_path("/docs/ab.txt")
    assert bracket.matches_path("/docs/[draft.txt")


def _file(path: Path, text: str = "12345", modified: str = "2024-06-01") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    timestamp = datetime.fromisoformat(modified).timestamp()
    os.utime(path, (timestamp, timestamp))
    return path


def _found(root: Path, **criteria: Any) -> set[str]:  # noqa: ANN401
    return {Path(path).name for path in Crawler(root).find(**criteria)}


@pytest.mark.parametrize(
    ("criteria", "is_found"),
    [
        ({"min_size": 5}, True),
        ({"min_size": "5 B", "max_size": "1kb"}, True),
        ({"max_size": 4}, False),
        ({"min_size": "1 KB"}, False),
        ({"modified_after": "2024-06-01"}, True),
        ({"modified_after": "2024-06-02"}, False),
        ({"modified_before": "2024-05-31"}, False),
        ({"modified_before": date(2024, 6, 1)}, True),
        ({"modified_after": datetime(2024, 5, 1), "min_size": 5}, True),
    ],
)
def test_size_and_date(
    tmp_path: Path,
    criteria: Any,  # noqa: ANN401
    is_found: bool,
) -> None:
    _file(tmp_path / "a.txt")

    assert _found(tmp_path, **criteria) == ({"a.txt"} if is_found else set())


def test_a_day_without_a_time_is_the_whole_day(tmp_path: Path) -> None:
    _file(tmp_path / "noon.txt", modified="2024-06-01T12:00:00")

    assert _found(tmp_path, modified_before="2024-06-01")
    assert not _found(tmp_path, modified_before="2024-06-01T11:00:00")


@pytest.mark.parametrize("size", ["10 QB", "big", "-1", -1, "1,5 MB"])
def test_a_wrong_size_is_named(tmp_path: Path, size: int | str) -> None:
    with pytest.raises(ValueError, match="min_size"):
        Crawler(tmp_path).find(min_size=size)


@pytest.mark.parametrize(
    ("text", "expected"),
    [("0", 0), ("2048", 2048), ("1.5g", 1610612736), ("10 MiB", 10485760)],
)
def test_parse_size(text: str, expected: int) -> None:
    assert parse_size(text) == expected


def test_several_categories(tmp_path: Path) -> None:
    for name in ("a.jpg", "b.mp4", "c.txt"):
        _file(tmp_path / name)

    assert _found(tmp_path, category=["images", "video"]) == {"a.jpg", "b.mp4"}
    assert _found(tmp_path, category="images") == {"a.jpg"}


@pytest.mark.parametrize(
    "criteria",
    [
        {"extensions": []},
        {"extensions": ["."]},
        {"category": []},
        {"pattern": ""},
        {"name": ""},
        {"regex": ""},
        {"contains": ""},
        {"properties": {}},
    ],
)
def test_an_empty_criterion_does_not_match_every_file(
    tmp_path: Path, criteria: Any  # noqa: ANN401
) -> None:
    with pytest.raises(ValueError, match=r"empty|Not a file extension"):
        Crawler(tmp_path).find(**criteria)


def test_an_extension_of_two_parts(tmp_path: Path) -> None:
    for name in ("a.tar.gz", "b.gz", ".tar.gz", "c.tar"):
        _file(tmp_path / name)

    assert _found(tmp_path, extensions="tar.gz") == {"a.tar.gz"}
    assert _found(tmp_path, extensions=["GZ"]) == {"a.tar.gz", "b.gz", ".tar.gz"}


def test_a_wrong_pattern_names_itself(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Not a regular expression"):
        Crawler(tmp_path).find(regex="[")
    with pytest.raises(ValueError, match="Not a file name pattern"):
        Crawler(tmp_path).find("[z-a].txt")


def test_a_file_that_vanished_is_left_out(tmp_path: Path) -> None:
    path = _file(tmp_path / "a.txt")
    crawler = Crawler(tmp_path)
    crawler.scan()
    path.unlink()

    assert crawler.find(min_size=1) == []
    assert crawler.find(contains="1") == []


def test_contains_finds_text_in_any_case(tmp_path: Path) -> None:
    _file(tmp_path / "a.log", "line\nAn ERROR here\n")
    _file(tmp_path / "b.log", "all fine\n")

    assert _found(tmp_path, contains="error") == {"a.log"}


def test_contains_reads_utf16_and_leaves_out_binary_files(tmp_path: Path) -> None:
    (tmp_path / "windows.txt").write_text("Şirket error", encoding="utf-16")
    (tmp_path / "bom.txt").write_text("error", encoding="utf-8-sig")
    (tmp_path / "blob.bin").write_bytes(b"error\x00\x01")

    assert _found(tmp_path, contains="error") == {"windows.txt", "bom.txt"}
    assert _found(tmp_path, contains="şirket") == {"windows.txt"}


def test_contains_finds_text_across_two_chunks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("crawler._find.content._CHUNK_CHARACTERS", 4)
    _file(tmp_path / "a.txt", "abcERRORxyz")

    assert _found(tmp_path, contains="error") == {"a.txt"}
    assert _found(tmp_path, contains="errorz") == set()
