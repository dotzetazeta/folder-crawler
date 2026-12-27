from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from conftest import FakeExifTool
from conftest import names_in
from conftest import write_files
from crawler import Crawler
from crawler import ExifToolError
from crawler import read_properties


def test_find_by_property(tmp_path: Path, exiftool: FakeExifTool) -> None:
    write_files(tmp_path, {"a.docx": "", "b.docx": "", "c.docx": "", "d.txt": ""})
    exiftool.table = {
        "a.docx": {"Author": "ACME Ltd", "Pages": 3},
        "b.docx": {"Author": "Somebody"},
    }
    crawler = Crawler(tmp_path)

    found = crawler.find("*.docx", properties={"author": "*acme*"})

    assert found == [(tmp_path / "a.docx").as_posix()]
    assert crawler.find(properties={"Author": "*", "Pages": 3}) == found
    # The text file was sorted out before ExifTool started.
    assert (tmp_path / "d.txt").as_posix() not in exiftool.runs[0]


def test_one_item_of_a_list_is_enough(tmp_path: Path, exiftool: FakeExifTool) -> None:
    write_files(tmp_path, {"a.jpg": ""})
    exiftool.table = {"a.jpg": {"Keywords": ["sea", "summer"]}}

    assert Crawler(tmp_path).find(properties={"Keywords": "summer"})
    assert not Crawler(tmp_path).find(properties={"Keywords": "winter"})


def test_file_info_with_properties(tmp_path: Path, exiftool: FakeExifTool) -> None:
    write_files(tmp_path, {"a.jpg": "", "b.jpg": ""})
    exiftool.table = {"a.jpg": {"Model": "X100"}}

    first, second = Crawler(tmp_path).file_info(properties="Model")

    assert first.properties == {"Model": "X100"}
    assert second.properties == {}


def test_many_files_share_a_process(
    tmp_path: Path, exiftool: FakeExifTool, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("crawler._find.properties._FILES_PER_PROCESS", 2)
    write_files(tmp_path, {"1": "", "2": "", "3": ""})

    assert len(read_properties(Crawler(tmp_path).find(), ["Author"])) == 3
    assert [len(run) for run in exiftool.runs] == [3, 2]


def test_no_files_start_no_process(exiftool: FakeExifTool) -> None:
    assert read_properties([]) == {}
    assert exiftool.runs == []


def test_photos_go_to_the_month_they_were_taken(
    tmp_path: Path, exiftool: FakeExifTool
) -> None:
    write_files(tmp_path, {"a.jpg": "", "b.mov": "", "c.jpg": "", "d.png": ""})
    exiftool.table = {
        "a.jpg": {"DateTimeOriginal": "2023:07:04 10:00:00"},
        "b.mov": {"CreateDate": "2022:01:02 10:00:00+03:00"},
        "c.jpg": {"DateTimeOriginal": "0000:00:00 00:00:00"},
    }
    crawler = Crawler(tmp_path)

    crawler.move(crawler.find(), tmp_path / "out", subfolder="{taken:%Y/%m}")

    assert names_in(tmp_path / "out") == [
        "2022/01/b.mov",
        "2023/07/a.jpg",
        "undated/c.jpg",
        "undated/d.png",
    ]


def test_without_exiftool_the_error_says_how_to_install_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_files(tmp_path, {"a.jpg": ""})
    monkeypatch.setattr("crawler._find.properties.shutil.which", lambda _name: None)

    with pytest.raises(ExifToolError, match="winget install"):
        Crawler(tmp_path).find(properties={"Author": "*"})


def test_an_exiftool_that_does_not_work_is_an_error(
    tmp_path: Path, exiftool: FakeExifTool, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_files(tmp_path, {"a.jpg": ""})
    exiftool.status = 2
    with pytest.raises(ExifToolError, match="no perl"):
        read_properties([tmp_path / "a.jpg"])

    def garbage(*_args: object, **_options: object) -> object:
        return subprocess.CompletedProcess([], 0, b"not json", b"")

    monkeypatch.setattr("crawler._find.properties.subprocess.run", garbage)
    with pytest.raises(ExifToolError, match="no usable answer"):
        read_properties([tmp_path / "a.jpg"])


def test_a_name_that_is_none_is_refused(tmp_path: Path, exiftool: FakeExifTool) -> None:
    # It would reach ExifTool as an option, and some options write files.
    with pytest.raises(ValueError, match="Not a property name"):
        read_properties([tmp_path / "a.jpg"], ["Author=me"])
    assert exiftool.runs == []


def test_a_line_break_in_a_name_is_left_out(exiftool: FakeExifTool) -> None:
    assert read_properties(["/tmp/a\n-delete_original!"]) != {}
    assert exiftool.runs == []


@pytest.mark.skipif(shutil.which("exiftool") is None, reason="needs ExifTool")
def test_the_real_exiftool(tmp_path: Path) -> None:
    photo = tmp_path / "Şehir ağaç.jpg"
    image = pytest.importorskip("PIL.Image")
    exif = image.Exif()
    exif[0x013B] = "Ada"  # Artist
    exif[0x9003] = "2023:07:04 10:00:00"  # DateTimeOriginal
    image.new("RGB", (4, 4)).save(photo, exif=exif)
    write_files(tmp_path, {"notes.txt": "x"})
    crawler = Crawler(tmp_path)

    assert crawler.find(properties={"Artist": "ada"}) == [photo.as_posix()]
    assert read_properties([photo], "Artist") == {photo.as_posix(): {"Artist": "Ada"}}
    crawler.move([photo], tmp_path / "out", subfolder="{taken:%Y}")
    assert (tmp_path / "out/2023/Şehir ağaç.jpg").exists()
