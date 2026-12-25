from __future__ import annotations

import gzip
from datetime import datetime
from pathlib import Path

import pytest

from conftest import write_files
from crawler import Crawler
from crawler import IncompleteError
from crawler import compress


@pytest.fixture
def archives(tmp_path: Path) -> Path:
    write_files(
        tmp_path / "work",
        {"contract.docx": "terms", "photos/a.jpg": "12345", "notes.txt": "x"},
    )
    root = tmp_path / "archives"
    root.mkdir()
    compress([tmp_path / "work"], root / "work.zip")
    compress([tmp_path / "work"], root / "work.tar.gz")
    (root / "notes.txt.gz").write_bytes(gzip.compress(b"notes"))
    write_files(root, {"contract.docx": "not in an archive"})
    return root


def test_find_in_archives_by_name(archives: Path) -> None:
    found = Crawler(archives).find_in_archives(name="contract")

    places = [(Path(item.archive).name, item.name) for item in found]
    assert places == [
        ("work.tar.gz", "work/contract.docx"),
        ("work.zip", "work/contract.docx"),
    ]
    assert found[0].size == 5
    assert found[0].modified.date() == datetime.now().date()


@pytest.mark.parametrize(
    ("criteria", "names"),
    [
        ({"pattern": "*.jpg"}, ["work/photos/a.jpg"]),
        ({"pattern": "work/photos/*"}, ["work/photos/a.jpg"]),
        ({"category": "images"}, ["work/photos/a.jpg"]),
        ({"extensions": "docx"}, ["work/contract.docx"]),
        ({"min_size": 5, "extensions": "jpg"}, ["work/photos/a.jpg"]),
        ({"modified_before": "2001-01-01"}, []),
    ],
)
def test_criteria(archives: Path, criteria: dict[str, str], names: list[str]) -> None:
    crawler = Crawler(archives)

    found = crawler.find_in_archives(**criteria)  # type: ignore[arg-type]

    assert [item.name for item in found if item.archive.endswith(".zip")] == names


def test_the_size_in_a_gz_file_is_unknown(archives: Path) -> None:
    found = Crawler(archives).find_in_archives(name="notes")

    assert [item.size for item in found] == [None, 1, 1]


def test_damaged_archives_are_reported(archives: Path) -> None:
    (archives / "broken.zip").write_bytes(b"no archive")

    with pytest.raises(IncompleteError, match=r"broken\.zip") as caught:
        Crawler(archives).find_in_archives("*.docx")

    assert len(list(caught.value.done)) == 2
