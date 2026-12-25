from __future__ import annotations

import gzip
import io
import struct
import sys
import tarfile
import time
import zipfile
import zlib
from pathlib import Path

import pytest

from crawler import ExtractionLimitError
from crawler import IncompleteError
from crawler import UnsupportedArchiveError
from crawler import extract
from crawler._archives.deflate64 import Deflate64Reader
from crawler._archives.zip_members import member_time
from crawler._archives.zip_members import open_zip_member
from crawler.archives import NO_EXTRACTION_LIMITS
from crawler.archives import ExtractionLimits
from crawler.archives import is_archive_name
from crawler.archives import iter_archive_members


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


def test_extract_reports_unsupported_compression(tmp_path: Path) -> None:
    archive = _zip(tmp_path / "big.zip", {"a.txt": b"first", "b.txt": b"second"})
    _with_method(archive, "a.txt", 98)

    with pytest.raises(IncompleteError) as caught:
        extract(archive, tmp_path / "out")

    assert "PPMd" in caught.value.failed["a.txt"]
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


# Less common archives and damaged ones: what is read, what is skipped, and why.


def _set_flag(path: Path, name: str, flag: int) -> Path:
    """Set a general purpose flag of member `name`, such as 1 for encrypted."""
    data = bytearray(path.read_bytes())
    encoded = name.encode("ascii")
    for signature, offset in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
        start = 0
        while (found := data.find(signature, start)) != -1:
            start = found + 4
            name_at = found + (30 if signature == b"PK\x03\x04" else 46)
            if data[name_at : name_at + len(encoded)] == encoded:
                data[found + offset] |= flag
    path.write_bytes(bytes(data))
    return path


def test_reader_works_as_a_context_manager(tmp_path: Path) -> None:
    archive = _zip(tmp_path / "a.zip", {"a.txt": b"alpha"})

    for _member, reader in iter_archive_members(archive):
        assert reader is not None
        with reader as stream:
            assert stream.readable()
            assert stream.read() == b"alpha"


def test_unknown_archive_type_is_an_error(tmp_path: Path) -> None:
    archive = tmp_path / "old.rar"
    archive.write_bytes(b"Rar!")

    with pytest.raises(UnsupportedArchiveError, match=r"old\.rar"):
        list(iter_archive_members(archive))


def test_name_tells_the_format_of_a_file_with_another_extension(
    tmp_path: Path,
) -> None:
    archive = _zip(tmp_path / "download.bin", {"a.txt": b"alpha"})

    names = [member.name for member, _ in iter_archive_members(archive, name="d.zip")]

    assert names == ["a.txt"]


def test_zip_and_tar_directories_are_left_out(tmp_path: Path) -> None:
    zip_archive = tmp_path / "a.zip"
    with zipfile.ZipFile(zip_archive, "w") as zip_file:
        zip_file.writestr("folder/", b"")  # a directory entry
        zip_file.writestr("folder/a.txt", b"alpha")
    tar_archive = tmp_path / "a.tar.gz"
    with tarfile.open(tar_archive, "w:gz") as tar_file:
        folder = tarfile.TarInfo("folder")
        folder.type = tarfile.DIRTYPE
        tar_file.addfile(folder)

    assert list(_read_all(zip_archive)) == ["folder/a.txt"]
    assert _read_all(tar_archive) == {}


def test_tar_links_are_listed_but_not_read(tmp_path: Path) -> None:
    archive = tmp_path / "links.tar.gz"
    with tarfile.open(archive, "w:gz") as tar_file:
        link = tarfile.TarInfo("shortcut")
        link.type = tarfile.SYMTYPE
        link.linkname = "target.txt"
        tar_file.addfile(link)

    found = [
        (m.name, m.readable, m.reason, r) for m, r in iter_archive_members(archive)
    ]

    assert found == [("shortcut", False, "link or special file", None)]


def test_tar_gz_and_gz_file_objects_are_read(tmp_path: Path) -> None:
    tar_bytes = _tar_gz(tmp_path / "a.tar.gz", {"a.txt": b"alpha"}).read_bytes()
    gz_bytes = gzip.compress(b"log line\n")

    tar_members = iter_archive_members(io.BytesIO(tar_bytes), name="a.tar.gz")
    gz_members = iter_archive_members(io.BytesIO(gz_bytes), name="server.log.gz")

    assert [m.name for m, _ in tar_members] == ["a.txt"]
    for member, reader in gz_members:
        assert reader is not None
        assert (member.name, member.size, reader.read()) == (
            "server.log",
            None,
            b"log line\n",
        )


def test_encrypted_zip_members_are_not_read(tmp_path: Path) -> None:
    archive = _zip(tmp_path / "secret.zip", {"a.txt": b"alpha"})
    _set_flag(archive, "a.txt", 0x1)

    found = [(m.reason, r) for m, r in iter_archive_members(archive)]

    assert found == [("encrypted", None)]


def test_bzip2_zip_members_are_read(tmp_path: Path) -> None:
    archive = tmp_path / "bz.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_BZIP2) as zip_file:
        zip_file.writestr("a.txt", b"alpha")

    assert _read_all(archive) == {"a.txt": b"alpha"}


def test_zip_member_whose_module_is_missing_is_skipped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive = tmp_path / "xz.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_LZMA) as zip_file:
        zip_file.writestr("a.txt", b"alpha")
    # A Python built without lzma, as some minimal Linux builds are.
    monkeypatch.setitem(sys.modules, "lzma", None)

    found = [(m.readable, m.reason) for m, _ in iter_archive_members(archive)]

    assert found[0][0] is False
    assert "LZMA" in (found[0][1] or "")


def test_zip_member_with_an_impossible_date_gets_time_zero(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def overflow(_value: object) -> float:
        raise OverflowError("date out of range")

    monkeypatch.setattr(time, "mktime", overflow)

    assert member_time(zipfile.ZipInfo("a.txt")) == 0.0


def test_closed_zip_file_cannot_open_a_deflate64_member() -> None:
    zip_file = zipfile.ZipFile(io.BytesIO(), "w")
    zip_file.close()
    info = zipfile.ZipInfo("a.txt")
    info.compress_type = 9

    with pytest.raises(zipfile.BadZipFile, match="closed"):
        open_zip_member(zip_file, info)


def _deflate64_parts(tmp_path: Path, content: bytes) -> tuple[bytes, zipfile.ZipInfo]:
    """Return the bytes of a Deflate64 zip file and the info of its member."""
    archive = _deflate64_zip(tmp_path / "windows.zip", "big.txt", content)
    data = archive.read_bytes()
    with zipfile.ZipFile(io.BytesIO(data)) as zip_file:
        return data, zip_file.getinfo("big.txt")


def test_deflate64_reader_is_a_readable_context_manager(tmp_path: Path) -> None:
    data, info = _deflate64_parts(tmp_path, b"alpha " * 100)

    with Deflate64Reader(io.BytesIO(data), info) as reader:
        assert reader.readable()
        assert reader.read(5) == b"alpha"


def test_deflate64_member_cut_off_is_an_error(tmp_path: Path) -> None:
    data, info = _deflate64_parts(tmp_path, b"alpha " * 1000)
    cut_off = data[: 30 + len("big.txt") + 10]  # the header and 10 packed bytes

    with pytest.raises(zipfile.BadZipFile, match="data ends early"):
        Deflate64Reader(io.BytesIO(cut_off), info).read()


def test_deflate64_member_with_a_wrong_crc_is_an_error(tmp_path: Path) -> None:
    data, info = _deflate64_parts(tmp_path, b"alpha " * 100)
    info.CRC ^= 1

    with pytest.raises(zipfile.BadZipFile, match="bad CRC"):
        Deflate64Reader(io.BytesIO(data), info).read()


@pytest.mark.parametrize(
    ("damaged", "message"),
    [(b"PK", "truncated local header"), (b"XY" * 20, "bad local header")],
)
def test_deflate64_member_with_a_damaged_header_is_an_error(
    tmp_path: Path, damaged: bytes, message: str
) -> None:
    _data, info = _deflate64_parts(tmp_path, b"alpha")

    with pytest.raises(zipfile.BadZipFile, match=message):
        Deflate64Reader(io.BytesIO(damaged), info)
