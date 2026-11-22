from __future__ import annotations

import gzip
import io
import tarfile
import zipfile
from pathlib import Path

import pytest

from crawler import NO_EXTRACTION_LIMITS
from crawler import ExtractionLimitError
from crawler import ExtractionLimits
from crawler import extract
from crawler import is_archive_name
from crawler import iter_archive_members


def _zip(path: Path, members: dict[str, bytes]) -> Path:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zip_file:
        for name, data in members.items():
            zip_file.writestr(name, data)
    return path


def _tar_gz(path: Path, members: dict[str, bytes]) -> Path:
    with tarfile.open(path, "w:gz") as tar_file:
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar_file.addfile(info, io.BytesIO(data))
    return path


def _read_all(
    archive: Path, limits: ExtractionLimits | None = None
) -> dict[str, bytes]:
    contents: dict[str, bytes] = {}
    for member, reader in iter_archive_members(archive, limits=limits):
        assert reader is not None
        contents[member.name] = reader.read()
    return contents


@pytest.mark.parametrize(
    ("name", "expected"),
    [("a.zip", True), ("a.TAR.GZ", True), ("a.tgz", True), ("a.txt.gz", True)],
)
def test_is_archive_name_knows_the_readable_formats(name: str, expected: bool) -> None:
    assert is_archive_name(name) is expected


@pytest.mark.parametrize("name", ["a.7z", "a.rar", "a.tar", "report.pdf"])
def test_is_archive_name_leaves_other_files_alone(name: str) -> None:
    assert is_archive_name(name) is False


def test_iter_archive_members_streams_zip_members(tmp_path: Path) -> None:
    archive = _zip(tmp_path / "a.zip", {"dir/one.txt": b"one", "two.txt": b"two"})

    contents = _read_all(archive)

    assert contents == {"dir/one.txt": b"one", "two.txt": b"two"}


def test_iter_archive_members_streams_tar_gz_members(tmp_path: Path) -> None:
    archive = _tar_gz(tmp_path / "a.tar.gz", {"x/one.txt": b"one"})

    members = list(iter_archive_members(archive))

    assert members[0][0].name == "x/one.txt"
    assert members[0][0].size == 3


def test_iter_archive_members_reads_a_gz_file_as_one_member(tmp_path: Path) -> None:
    archive = tmp_path / "notes.txt.gz"
    archive.write_bytes(gzip.compress(b"hello"))

    contents = _read_all(archive)

    assert contents == {"notes.txt": b"hello"}


def test_iter_archive_members_accepts_a_file_object(tmp_path: Path) -> None:
    archive = _zip(tmp_path / "a.zip", {"one.txt": b"one"})

    with archive.open("rb") as handle:
        names = [member.name for member, _ in iter_archive_members(handle)]

    assert names == ["one.txt"]


def test_iter_archive_members_needs_a_name_for_anonymous_streams() -> None:
    with pytest.raises(ValueError, match="name="):
        list(iter_archive_members(io.BytesIO(b"")))


def test_ratio_limit_stops_a_zip_bomb(tmp_path: Path) -> None:
    archive = _zip(tmp_path / "bomb.zip", {"zeros.bin": bytes(4 * 1024 * 1024)})
    limits = ExtractionLimits(max_ratio=10, ratio_floor_bytes=1024)

    with pytest.raises(ExtractionLimitError, match="ratio"):
        _read_all(archive, limits)


def test_total_size_limit_counts_bytes_actually_read(tmp_path: Path) -> None:
    archive = _tar_gz(tmp_path / "big.tar.gz", {"a": b"a" * 3000, "b": b"b" * 3000})
    limits = ExtractionLimits(max_total_bytes=4000, max_ratio=None)

    with pytest.raises(ExtractionLimitError, match="uncompressed bytes"):
        _read_all(archive, limits)


def test_member_limit_counts_files(tmp_path: Path) -> None:
    archive = _zip(tmp_path / "many.zip", {"a": b"a", "b": b"b", "c": b"c"})

    with pytest.raises(ExtractionLimitError, match="members"):
        _read_all(archive, ExtractionLimits(max_members=2))


def test_no_limits_reads_everything(tmp_path: Path) -> None:
    archive = _zip(tmp_path / "zeros.zip", {"zeros.bin": bytes(4 * 1024 * 1024)})

    contents = _read_all(archive, NO_EXTRACTION_LIMITS)

    assert len(contents["zeros.bin"]) == 4 * 1024 * 1024


def test_extract_applies_limits(tmp_path: Path) -> None:
    archive = _zip(tmp_path / "bomb.zip", {"zeros.bin": bytes(4 * 1024 * 1024)})
    limits = ExtractionLimits(max_ratio=10, ratio_floor_bytes=1024)

    with pytest.raises(ExtractionLimitError):
        extract(archive, tmp_path / "out", limits=limits)

    assert not (tmp_path / "out" / "zeros.bin").exists()
