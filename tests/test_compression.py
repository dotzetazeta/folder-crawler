from __future__ import annotations

import gzip
import io
import tarfile
import zipfile
from pathlib import Path

import pytest

from conftest import write_files
from crawler import CrawlerError
from crawler import DamagedArchiveError
from crawler import ExtractionLimitError
from crawler import IncompleteError
from crawler import UnsafePathError
from crawler import UnsupportedArchiveError
from crawler import compress
from crawler import extract
from crawler.archives import archive_format


@pytest.fixture
def source_dir(tmp_path: Path) -> Path:
    root = tmp_path / "data"
    write_files(root, {"one.txt": "one", "sub/two.txt": "two", ".dot": "dot"})
    (root / "empty").mkdir()
    return root


@pytest.mark.parametrize(
    ("name", "expected"),
    [("a.zip", "zip"), ("a.tar.gz", "tar.gz"), ("A.TGZ", "tar.gz"), ("a.txt.gz", "gz")],
)
def test_archive_format_follows_the_extension(name: str, expected: str) -> None:
    assert archive_format(name) == expected


def test_archive_format_rejects_unknown_extensions() -> None:
    with pytest.raises(UnsupportedArchiveError):
        archive_format("a.rar")


@pytest.mark.parametrize("archive_name", ["data.zip", "data.tar.gz"])
def test_compress_and_extract_round_trip(
    source_dir: Path, tmp_path: Path, archive_name: str
) -> None:
    archive = compress([source_dir], tmp_path / archive_name)

    extracted = extract(archive, tmp_path / "out")

    restored = tmp_path / "out" / "data"
    assert len(extracted) == 3
    assert (restored / "sub" / "two.txt").read_text(encoding="utf-8") == "two"
    assert (restored / ".dot").read_text(encoding="utf-8") == "dot"
    assert (restored / "empty").is_dir()


def test_compress_refuses_to_overwrite_by_default(
    source_dir: Path, tmp_path: Path
) -> None:
    archive = tmp_path / "data.zip"
    archive.write_bytes(b"keep")

    with pytest.raises(FileExistsError):
        compress([source_dir], archive)
    assert archive.read_bytes() == b"keep"


def test_compress_leaves_no_archive_when_interrupted(
    source_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def interrupt(*_args: object, **_kwargs: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(zipfile.ZipFile, "write", interrupt)
    with pytest.raises(KeyboardInterrupt):
        compress([source_dir], tmp_path / "data.zip")

    assert sorted(path.name for path in tmp_path.iterdir()) == ["data"]


@pytest.mark.parametrize("name", ["one.zip", "one.tar.gz", "one.txt.gz"])
def test_extract_reports_files_that_exist(
    source_dir: Path, tmp_path: Path, name: str
) -> None:
    archive = compress([source_dir / "one.txt"], tmp_path / name)
    target = tmp_path / "one.txt"
    target.write_text("local", encoding="utf-8")

    with pytest.raises(IncompleteError, match="exists"):
        extract(archive)
    assert extract(archive, if_exists="skip") == []
    assert target.read_text(encoding="utf-8") == "local"
    numbered = tmp_path / "one-01.txt"
    assert extract(archive, if_exists="rename") == [numbered.as_posix()]
    assert extract(archive, if_exists="overwrite") == [target.as_posix()]
    assert target.read_text(encoding="utf-8") == "one"


def test_extract_zip_rejects_paths_outside_the_destination(tmp_path: Path) -> None:
    archive = tmp_path / "evil.zip"
    with zipfile.ZipFile(archive, "w") as zip_file:
        zip_file.writestr("../escaped.txt", "x")

    with pytest.raises(UnsafePathError):
        extract(archive, tmp_path / "out")
    assert not (tmp_path / "escaped.txt").exists()


def test_extract_tar_gz_skips_links(tmp_path: Path) -> None:
    archive = tmp_path / "links.tar.gz"
    with tarfile.open(archive, "w:gz") as tar_file:
        link = tarfile.TarInfo("link")
        link.type = tarfile.SYMTYPE
        link.linkname = "/etc/passwd"
        tar_file.addfile(link)
        data = b"content"
        member = tarfile.TarInfo("file.txt")
        member.size = len(data)
        tar_file.addfile(member, io.BytesIO(data))

    extracted = extract(archive, tmp_path / "out")

    assert [Path(path).name for path in extracted] == ["file.txt"]
    assert not (tmp_path / "out" / "link").exists()


def test_compress_with_root_rejects_sources_outside_it(
    source_dir: Path, tmp_path: Path
) -> None:
    with pytest.raises(ValueError, match="not below"):
        compress([source_dir], tmp_path / "x.zip", root=source_dir / "sub")


def test_compress_to_gz_packs_one_file(tmp_path: Path) -> None:
    log = tmp_path / "server.log"
    log.write_text("line\n", encoding="utf-8")

    archive = compress([log], tmp_path / "server.log.gz")

    with gzip.open(archive, "rt", encoding="utf-8") as reader:
        assert reader.read() == "line\n"


def test_compress_to_gz_refuses_several_files(tmp_path: Path) -> None:
    files = [tmp_path / "a.txt", tmp_path / "b.txt"]
    for path in files:
        path.write_text("x", encoding="utf-8")

    with pytest.raises(ValueError, match="holds one file, not 2"):
        compress(files, tmp_path / "both.gz")


def test_extract_decompresses_a_gz_file(tmp_path: Path) -> None:
    archive = tmp_path / "notes.txt.gz"
    archive.write_bytes(gzip.compress(b"notes"))

    extracted = extract(archive, tmp_path / "out")

    assert extracted == [(tmp_path / "out" / "notes.txt").as_posix()]
    assert (tmp_path / "out" / "notes.txt").read_bytes() == b"notes"


def test_compress_names_a_missing_source(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="No such file or directory"):
        compress([tmp_path / "missing.txt"], tmp_path / "a.zip")


def test_an_existing_archive_can_get_another_name(
    source_dir: Path, tmp_path: Path
) -> None:
    write_files(tmp_path, {"data.zip": "old"})

    archive = compress([source_dir], tmp_path / "data.zip", if_exists="rename")

    assert Path(archive).name == "data-01.zip"


def test_two_files_with_one_name_are_refused(tmp_path: Path) -> None:
    write_files(tmp_path, {"a/x.txt": "1", "b/x.txt": "2"})
    files = [tmp_path / "a/x.txt", tmp_path / "b/x.txt"]

    with pytest.raises(ValueError, match="pass a root"):
        compress(files, tmp_path / "x.zip")
    archive = compress(files, tmp_path / "x.zip", root=tmp_path)

    with zipfile.ZipFile(archive) as zip_file:
        assert zip_file.namelist() == ["a/x.txt", "b/x.txt"]


def test_an_archive_without_files_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="No files"):
        compress([], tmp_path / "x.zip")

    assert list(tmp_path.iterdir()) == []


def test_compress_dry_run_writes_nothing(source_dir: Path, tmp_path: Path) -> None:
    archive = compress([source_dir], tmp_path / "x.zip", dry_run=True)

    assert archive == (tmp_path / "x.zip").as_posix()
    assert not Path(archive).exists()


@pytest.mark.parametrize("name", ["data.zip", "data.tar.gz"])
def test_remove_originals_after_the_check(
    source_dir: Path, tmp_path: Path, name: str
) -> None:
    archive = compress([source_dir], tmp_path / name, remove_originals=True)

    assert not source_dir.exists()
    assert len(extract(archive, tmp_path / "out")) == 3


def test_remove_original_of_a_gz_file(tmp_path: Path) -> None:
    write_files(tmp_path, {"server.log": "line"})

    # The name in a .gz file follows the archive, not the packed file.
    compress([tmp_path / "server.log"], tmp_path / "old.gz", remove_originals=True)

    assert [path.name for path in tmp_path.iterdir()] == ["old.gz"]


def test_an_original_that_changed_meanwhile_stays(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_files(tmp_path, {"a.log": "1", "b.log": "1"})
    write = zipfile.ZipFile.write

    def write_then_change(self: zipfile.ZipFile, path: str, name: str) -> None:
        write(self, path, name)
        if name == "a.log":
            Path(path).write_text("1 and more", encoding="utf-8")

    monkeypatch.setattr(zipfile.ZipFile, "write", write_then_change)
    files = [tmp_path / "a.log", tmp_path / "b.log"]

    with pytest.raises(IncompleteError, match="not the same") as caught:
        compress(files, tmp_path / "logs.zip", remove_originals=True)

    assert list(caught.value.failed) == [files[0].as_posix()]
    assert files[0].read_text(encoding="utf-8") == "1 and more"
    assert not files[1].exists()


@pytest.mark.parametrize("name", ["data.zip", "data.tar.gz"])
def test_extract_single_members(source_dir: Path, tmp_path: Path, name: str) -> None:
    archive = compress([source_dir], tmp_path / name)

    found = extract(archive, tmp_path / "out", members="data/one.txt")

    assert found == [(tmp_path / "out/data/one.txt").as_posix()]
    with pytest.raises(IncompleteError) as caught:
        extract(archive, tmp_path / "out", members=["data/three.txt"])
    assert caught.value.failed == {"data/three.txt": "not in the archive"}


def test_extract_one_member_of_a_gz_file(tmp_path: Path) -> None:
    (tmp_path / "a.txt.gz").write_bytes(gzip.compress(b"a"))

    with pytest.raises(IncompleteError, match="not in the archive"):
        extract(tmp_path / "a.txt.gz", members=["b.txt"])


def test_extract_max_size_and_limits(tmp_path: Path) -> None:
    write_files(tmp_path, {"zeros.txt": "0" * 3_000_000})
    archive = compress([tmp_path / "zeros.txt"], tmp_path / "zeros.zip")

    with pytest.raises(ExtractionLimitError):
        extract(archive, tmp_path / "a", max_size="1 MB", limits=False)
    extract(archive, tmp_path / "b", limits=False)

    assert not (tmp_path / "a/zeros.txt").exists()
    assert (tmp_path / "b/zeros.txt").stat().st_size == 3_000_000


@pytest.mark.parametrize("name", ["data.zip", "data.tar.gz", "one.txt.gz"])
def test_a_damaged_archive_is_an_error_of_the_package(
    source_dir: Path, tmp_path: Path, name: str
) -> None:
    archive = tmp_path / name
    source = source_dir / "one.txt" if name == "one.txt.gz" else source_dir
    compress([source], archive)
    archive.write_bytes(archive.read_bytes()[:-20])

    with pytest.raises(DamagedArchiveError, match=name) as caught:
        extract(archive, tmp_path / "out")

    assert isinstance(caught.value, CrawlerError)
