from __future__ import annotations

import gzip
import io
import struct
import tarfile
import zipfile
import zlib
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


def _with_method(path: Path, name: str, method: int) -> Path:
    """Rewrite the compression method of member `name`, as Deflate64 zips have."""
    data = bytearray(path.read_bytes())
    encoded = name.encode("ascii")
    for signature, offset in ((b"PK\x03\x04", 8), (b"PK\x01\x02", 10)):
        start = 0
        while (found := data.find(signature, start)) != -1:
            start = found + 4
            name_at = found + (30 if signature == b"PK\x03\x04" else 46)
            if data[name_at : name_at + len(encoded)] == encoded:
                data[found + offset : found + offset + 2] = method.to_bytes(2, "little")
    path.write_bytes(bytes(data))
    return path


def test_iter_archive_members_skips_unsupported_compression(tmp_path: Path) -> None:
    archive = _zip(tmp_path / "big.zip", {"a.txt": b"first", "b.txt": b"second"})
    _with_method(archive, "a.txt", 98)

    found = {}
    for member, reader in iter_archive_members(archive):
        found[member.name] = (member.readable, member.reason, reader is not None)
        if reader is not None:
            assert reader.read() == b"second"

    assert found["a.txt"][0] is False
    assert "PPMd" in (found["a.txt"][1] or "")
    assert found["b.txt"] == (True, None, True)


def test_extract_skips_unsupported_compression(tmp_path: Path) -> None:
    archive = _zip(tmp_path / "big.zip", {"a.txt": b"first", "b.txt": b"second"})
    _with_method(archive, "a.txt", 98)

    extract(archive, tmp_path / "out")

    assert not (tmp_path / "out" / "a.txt").exists()
    assert (tmp_path / "out" / "b.txt").read_bytes() == b"second"


def _deflate64_zip(path: Path, name: str, content: bytes) -> Path:
    """Write a zip file with one member packed with Deflate64, as Windows does."""
    inflate64 = pytest.importorskip("inflate64")
    deflater = inflate64.Deflater()
    packed = deflater.deflate(content) + deflater.flush()
    encoded = name.encode("ascii")
    crc = zlib.crc32(content)
    sizes = struct.pack("<3L", crc, len(packed), len(content))
    local = b"PK\x03\x04" + struct.pack("<5H", 21, 0, 9, 0, 0x21) + sizes
    local += struct.pack("<2H", len(encoded), 0) + encoded
    central = b"PK\x01\x02" + struct.pack("<6H", 21, 21, 0, 9, 0, 0x21) + sizes
    central += struct.pack("<5HLL", len(encoded), 0, 0, 0, 0, 0, 0) + encoded
    directory_offset = len(local) + len(packed)
    end = b"PK\x05\x06" + struct.pack(
        "<4HLLH", 0, 0, 1, 1, len(central), directory_offset, 0
    )
    path.write_bytes(local + packed + central + end)
    return path


def test_iter_archive_members_reads_deflate64(tmp_path: Path) -> None:
    content = b"Deflate64 member " * 10_000
    archive = _deflate64_zip(tmp_path / "windows.zip", "big.txt", content)

    found = []
    for member, reader in iter_archive_members(archive):
        assert reader is not None
        found.append((member.name, member.reason, reader.read()))

    assert found == [("big.txt", None, content)]


def test_extract_unpacks_deflate64(tmp_path: Path) -> None:
    content = "Gönderilmiş Öğeler\n".encode() * 5_000
    archive = _deflate64_zip(tmp_path / "windows.zip", "mail.txt", content)

    extract(archive, tmp_path / "out")

    assert (tmp_path / "out" / "mail.txt").read_bytes() == content
