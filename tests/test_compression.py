from __future__ import annotations

import gzip
import io
import tarfile
import zipfile
from pathlib import Path

import pytest

from conftest import write_files
from crawler import UnsafePathError
from crawler import UnsupportedArchiveError
from crawler import archive_format
from crawler import compress
from crawler import compress_gz
from crawler import decompress_gz
from crawler import extract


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


def test_extract_keeps_existing_files_unless_overwriting(
    source_dir: Path, tmp_path: Path
) -> None:
    archive = compress([source_dir / "one.txt"], tmp_path / "one.zip")
    target = tmp_path / "one.txt"
    target.write_text("local", encoding="utf-8")

    assert extract(archive) == []
    assert target.read_text(encoding="utf-8") == "local"
    assert extract(archive, overwrite=True) == [target.as_posix()]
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


def test_compress_gz_round_trip(tmp_path: Path) -> None:
    source = tmp_path / "log.txt"
    source.write_bytes(b"line\n")

    compressed = compress_gz(source)
    source.unlink()
    restored = decompress_gz(compressed)

    assert compressed == f"{source.as_posix()}.gz"
    assert restored == source.as_posix()
    assert source.read_bytes() == b"line\n"
    assert gzip.decompress(Path(compressed).read_bytes()) == b"line\n"


def test_compress_gz_archive_holds_exactly_one_file(
    source_dir: Path, tmp_path: Path
) -> None:
    sources = [source_dir / "one.txt", source_dir / "sub" / "two.txt"]

    with pytest.raises(ValueError, match="exactly one"):
        compress(sources, tmp_path / "both.gz")


def test_compress_with_root_rejects_sources_outside_it(
    source_dir: Path, tmp_path: Path
) -> None:
    with pytest.raises(ValueError, match="not below"):
        compress([source_dir], tmp_path / "x.zip", root=source_dir / "sub")
