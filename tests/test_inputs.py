from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from crawler import Crawler
from crawler import compress
from crawler import read_properties


@pytest.mark.parametrize(
    "call",
    [
        lambda crawler: crawler.remove("ab.txt"),
        lambda crawler: crawler.remove(Path("ab.txt")),
        lambda crawler: crawler.move("ab.txt", "out"),
        lambda crawler: crawler.copy("ab.txt", "out"),
        lambda crawler: crawler.rename("ab.txt", "b.txt"),
        lambda crawler: crawler.rename_case("ab.txt", "snake"),
        lambda crawler: crawler.strip("ab.py"),
        lambda crawler: crawler.file_info("ab.txt"),
        lambda crawler: crawler.compress("ab.txt", "ab.zip"),
        lambda _crawler: compress("ab.txt", "ab.zip"),
        lambda _crawler: read_properties("ab.txt"),
    ],
)
def test_one_path_instead_of_a_list_is_an_error(
    call: Callable[[Crawler], object], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "ab.txt").write_text("x", encoding="utf-8")

    with pytest.raises(TypeError, match=r"write \['ab\."):
        call(Crawler(tmp_path))

    assert [path.name for path in tmp_path.iterdir()] == ["ab.txt"]


def test_an_empty_path_does_not_mean_the_current_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    with pytest.raises(ValueError, match="Empty path"):
        Crawler(tmp_path).remove([""])


def test_one_name_instead_of_a_list_is_that_name(tmp_path: Path) -> None:
    (tmp_path / "skip").mkdir()
    (tmp_path / "skip" / "a.txt").write_text("x", encoding="utf-8")
    (tmp_path / "b.txt").write_text("x", encoding="utf-8")
    (tmp_path / "c.tmp").write_text("x", encoding="utf-8")
    crawler = Crawler(tmp_path, ignore_dirs="skip")

    found = crawler.find(extensions="txt")
    removed = crawler.clean_cache(dir_patterns=[], file_patterns="*.tmp")

    assert found == [(tmp_path / "b.txt").as_posix()]
    assert removed == [(tmp_path / "c.tmp").as_posix()]


@pytest.mark.parametrize(
    ("call", "accepted"),
    [
        (lambda crawler: crawler.find(category="pictures"), "'images'"),
        (lambda crawler: crawler.move([], "x", if_exists="ask"), "'skip'"),
        (lambda crawler: crawler.remove_duplicates(keep="best"), "'oldest'"),
        (lambda crawler: crawler.find_duplicates("size"), "'content'"),
        (lambda crawler: crawler.rename_case(["a"], "kebab"), "snake"),
        (lambda _crawler: compress([__file__], "a.zip", if_exists="skip"), "'rename'"),  # type: ignore[arg-type]
        (lambda _crawler: Crawler(sort_by="color"), "date"),  # type: ignore[arg-type]
        (lambda _crawler: Crawler(sort_order="up"), "desc"),  # type: ignore[arg-type]
    ],
)
def test_a_wrong_value_names_the_accepted_ones(
    call: Callable[[Crawler], object], accepted: str, tmp_path: Path
) -> None:
    for name in ("a.txt", "b.txt"):
        (tmp_path / name).write_text("same", encoding="utf-8")
    crawler = Crawler(tmp_path)

    with pytest.raises(ValueError, match=accepted):
        call(crawler)
