from __future__ import annotations

import builtins
import io
import os
import threading
import time
from collections.abc import Collection
from pathlib import Path

import py7zr
import pytest
from py7zr.exceptions import UnsupportedCompressionMethodError

from conftest import names_in
from conftest import write_files
from crawler import Crawler
from crawler import CrawlerError
from crawler import DamagedArchiveError
from crawler import ExtractionLimitError
from crawler import IncompleteError
from crawler import MissingPackageError
from crawler import UnsafePathError
from crawler import UnsupportedArchiveError
from crawler import compress
from crawler import extract
from crawler._cli import main
from crawler.archives import ExtractionLimits
from crawler.archives import archive_format
from crawler.archives import is_archive_name
from crawler.archives import iter_archive_members

LARGE = bytes(range(256)) * 20_000


@pytest.fixture
def packed(tmp_path: Path) -> Path:
    """An archive with files in folders, an empty file and an empty folder."""
    source = tmp_path / "source"
    write_files(source, {"a.txt": "a", "docs/b.txt": "bb", "docs/empty.txt": ""})
    (source / "large.bin").write_bytes(LARGE)
    (source / "nothing").mkdir()
    os.utime(source / "a.txt", (1_600_000_000, 1_600_000_000))
    target = tmp_path / "in" / "packed.7z"
    target.parent.mkdir()
    _pack(source, target)
    return target


def _pack(source: Path, target: Path) -> None:
    """Write an archive of everything below a folder, named below it."""
    with py7zr.SevenZipFile(target, "w") as archive:
        for path in sorted(source.rglob("*")):
            archive.write(path, path.relative_to(source).as_posix())


def _pack_as(target: Path, names: list[str]) -> Path:
    """Write an archive whose files have exactly these names, and them as content."""
    with py7zr.SevenZipFile(target, "w") as archive:
        for number, name in enumerate(names):
            archive.writestr(name, f"file-{number}")
        for info, name in zip(archive.header.files_info.files, names, strict=True):
            info["filename"] = name
    return target


def _read_all(
    archive: Path,
    *,
    limits: ExtractionLimits | None = None,
    only: Collection[str] | None = None,
) -> dict[str, bytes]:
    contents: dict[str, bytes] = {}
    for member, reader in iter_archive_members(archive, limits=limits, only=only):
        assert reader is not None
        contents[member.name] = reader.read()
    return contents


def _hide_py7zr(monkeypatch: pytest.MonkeyPatch) -> None:
    """Behave as if the extra `7z` was not installed."""
    import_module = builtins.__import__

    def without_py7zr(name: str, *args: object, **kwargs: object) -> object:
        if name in ("py7zr", "crawler._archives.seven_zip"):
            raise ImportError(name)
        return import_module(name, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(builtins, "__import__", without_py7zr)
    monkeypatch.setattr("importlib.util.find_spec", lambda _name: None)


# Reading


def test_every_file_is_read(packed: Path) -> None:
    contents = _read_all(packed)

    assert contents == {
        "a.txt": b"a",
        "docs/b.txt": b"bb",
        "docs/empty.txt": b"",
        "large.bin": LARGE,
    }


def test_a_member_has_its_size_and_date(packed: Path) -> None:
    members = {member.name: member for member, _ in iter_archive_members(packed)}

    assert members["a.txt"].size == 1
    assert members["a.txt"].mtime == pytest.approx(1_600_000_000)
    assert members["a.txt"].compressed_size is None


def test_an_open_file_is_read(packed: Path) -> None:
    stream = io.BytesIO(packed.read_bytes())

    names = [member.name for member, _ in iter_archive_members(stream, name="x.7z")]

    assert "docs/b.txt" in names


def test_an_empty_archive_has_no_members(tmp_path: Path) -> None:
    with py7zr.SevenZipFile(tmp_path / "empty.7z", "w"):
        pass

    assert _read_all(tmp_path / "empty.7z") == {}


def test_a_piece_is_as_long_as_was_asked_for(packed: Path) -> None:
    pieces: list[bytes] = []
    for _, reader in iter_archive_members(packed, only=["large.bin"]):
        assert reader is not None
        while piece := reader.read(1000):
            pieces.append(piece)

    assert {len(piece) for piece in pieces} == {1000}
    assert b"".join(pieces) == LARGE


def test_reading_can_stop_at_any_point(packed: Path) -> None:
    before = threading.active_count()

    for member, reader in iter_archive_members(packed):
        if member.name == "large.bin":
            assert reader is not None
            assert reader.read(4) == b"\0\1\2\3"
            # Long enough for the thread to have to wait with its next piece.
            time.sleep(0.2)
            break

    assert threading.active_count() == before


def test_full_paths_and_equal_names_are_all_read(tmp_path: Path) -> None:
    names = ["C:/Users/emma/1.txt", "/home/2.txt", "../3.txt", "same.txt", "same.txt"]

    contents = _read_all(_pack_as(tmp_path / "names.7z", names))

    assert list(contents) == [*names[:4], "same-01.txt"]
    assert contents["../3.txt"] == b"../3.txt"


@pytest.mark.parametrize("kind", ["zip", "tar.gz", "7z"])
def test_only_yields_the_files_named(packed: Path, tmp_path: Path, kind: str) -> None:
    archive = packed
    if kind != "7z":
        archive = tmp_path / f"packed.{kind}"
        compress([tmp_path / "source"], archive, root=tmp_path / "source")

    assert _read_all(archive, only=["docs/b.txt", "none"]) == {"docs/b.txt": b"bb"}
    assert _read_all(archive, only="a.txt") == {"a.txt": b"a"}
    assert _read_all(archive, only=[]) == {}


def test_only_works_for_a_gz_file(tmp_path: Path) -> None:
    write_files(tmp_path, {"a.txt": "a"})
    compress([tmp_path / "a.txt"], tmp_path / "a.txt.gz")

    assert _read_all(tmp_path / "a.txt.gz", only=["a.txt"]) == {"a.txt": b"a"}
    assert _read_all(tmp_path / "a.txt.gz", only=["b.txt"]) == {}


def test_limits_hold(packed: Path) -> None:
    with pytest.raises(ExtractionLimitError, match="more than 2 members"):
        _read_all(packed, limits=ExtractionLimits(max_members=2))
    with pytest.raises(ExtractionLimitError, match="uncompressed bytes"):
        _read_all(packed, limits=ExtractionLimits(max_total_bytes=1000))
    ratio = ExtractionLimits(None, None, max_ratio=2, ratio_floor_bytes=1000)
    with pytest.raises(ExtractionLimitError, match="compression ratio"):
        _read_all(packed, limits=ratio)


# Archives that cannot be read


@pytest.mark.parametrize("place", ["header", "content", "end", "short"])
def test_a_damaged_archive_is_named(packed: Path, tmp_path: Path, place: str) -> None:
    data = bytearray(packed.read_bytes())
    if place == "header":
        data[8:12] = b"\xff" * 4
    elif place == "content":
        data[60:90] = b"\xff" * 30
    elif place == "end":
        data[-20:] = b"\xff" * 20
    else:
        data = data[:6]
    packed.write_bytes(data)

    with pytest.raises(DamagedArchiveError, match=r"packed\.7z"):
        _read_all(packed)
    with pytest.raises(DamagedArchiveError):
        extract(packed, tmp_path / "out")


def test_a_changed_byte_is_noticed(tmp_path: Path) -> None:
    # Stored as it is, the content still unpacks; only the checksum tells.
    target = tmp_path / "stored.7z"
    with py7zr.SevenZipFile(target, "w", filters=[{"id": py7zr.FILTER_COPY}]) as file:
        file.writestr("hello world", "a.txt")
    target.write_bytes(target.read_bytes().replace(b"hello", b"jello"))

    with pytest.raises(DamagedArchiveError):
        extract(target, tmp_path / "out")

    assert not (tmp_path / "out" / "a.txt").exists()


@pytest.mark.parametrize("hides_names", [True, False])
def test_an_encrypted_archive_says_so(tmp_path: Path, hides_names: bool) -> None:
    write_files(tmp_path, {"a.txt": "a"})
    target = tmp_path / "secret.7z"
    with py7zr.SevenZipFile(
        target, "w", password="x", header_encryption=hides_names
    ) as archive:
        archive.write(tmp_path / "a.txt", "a.txt")

    with pytest.raises(UnsupportedArchiveError, match=r"secret\.7z is encrypted"):
        _read_all(target)


def test_a_compression_that_py7zr_does_not_know(
    packed: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*_args: object, **_kwargs: object) -> None:
        raise UnsupportedCompressionMethodError(b"\3", "BCJ2")

    monkeypatch.setattr(py7zr.SevenZipFile, "extract", refuse)

    with pytest.raises(UnsupportedArchiveError, match="unpack it with 7-Zip"):
        _read_all(packed)


def test_without_py7zr_the_error_says_what_to_install(
    packed: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert is_archive_name("a.7z")
    _hide_py7zr(monkeypatch)

    assert not is_archive_name("a.7z")
    with pytest.raises(MissingPackageError, match=r"folder-crawler\[7z\]"):
        extract(packed)
    with pytest.raises(IncompleteError) as caught:
        Crawler(packed.parent).find_in_archives()
    assert list(caught.value.failed) == [packed.as_posix()]


# Extracting and searching


def test_extract_writes_files_folders_and_dates(packed: Path, tmp_path: Path) -> None:
    written = extract(packed, tmp_path / "out")

    assert len(written) == 4
    assert (tmp_path / "out/large.bin").read_bytes() == LARGE
    assert (tmp_path / "out/nothing").is_dir()
    assert (tmp_path / "out/a.txt").stat().st_mtime == pytest.approx(1_600_000_000)


def test_extract_takes_one_file_and_names_a_missing_one(
    packed: Path, tmp_path: Path
) -> None:
    with pytest.raises(IncompleteError) as caught:
        extract(packed, tmp_path / "out", members=["docs/b.txt", "gone.txt"])

    assert caught.value.failed == {"gone.txt": "not in the archive"}
    assert names_in(tmp_path / "out") == ["docs/b.txt"]


def test_extract_keeps_a_file_that_exists(packed: Path, tmp_path: Path) -> None:
    write_files(tmp_path / "out", {"a.txt": "mine"})

    with pytest.raises(IncompleteError) as caught:
        extract(packed, tmp_path / "out")

    assert list(caught.value.failed) == ["a.txt"]
    assert (tmp_path / "out/a.txt").read_text(encoding="utf-8") == "mine"
    assert (tmp_path / "out/docs/b.txt").exists()


def test_extract_refuses_a_name_outside(tmp_path: Path) -> None:
    archive = _pack_as(tmp_path / "bad.7z", ["good.txt", "../outside.txt"])

    with pytest.raises(UnsafePathError):
        extract(archive, tmp_path / "out")

    assert not (tmp_path / "outside.txt").exists()


def test_a_link_is_left_out(tmp_path: Path) -> None:
    write_files(tmp_path / "in", {"real.txt": "a"})
    try:
        (tmp_path / "in" / "link.txt").symlink_to("real.txt")
    except OSError:
        pytest.skip("this system does not let the user make links")
    _pack(tmp_path / "in", tmp_path / "a.7z")

    reasons = {m.name: m.reason for m, _ in iter_archive_members(tmp_path / "a.7z")}
    extract(tmp_path / "a.7z", tmp_path / "out")

    assert reasons == {"link.txt": "link or special file", "real.txt": None}
    assert names_in(tmp_path / "out") == ["real.txt"]


def test_find_in_archives_unpacks_nothing(
    packed: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("unpacked")

    monkeypatch.setattr(py7zr.SevenZipFile, "extract", fail)

    found = Crawler(packed.parent).find_in_archives("*.txt", min_size=1)

    assert [(file.name, file.size) for file in found] == [
        ("a.txt", 1),
        ("docs/b.txt", 2),
    ]


def test_a_7z_file_is_not_written(tmp_path: Path) -> None:
    write_files(tmp_path, {"a.txt": "a"})

    assert archive_format("a.7Z") == "7z"
    with pytest.raises(CrawlerError, match=r"use \.zip or \.tar\.gz"):
        compress([tmp_path / "a.txt"], tmp_path / "a.7z")

    assert not (tmp_path / "a.7z").exists()


def test_the_command_line_reads_7z_files(
    packed: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = packed.parent.as_posix()

    assert main(["find", "b.txt", "--root", root, "--inside-archives"]) == 0
    assert "packed.7z!/docs/b.txt" in capsys.readouterr().out
    assert main(["extract", str(packed), "--to", str(tmp_path / "out")]) == 0
    assert (tmp_path / "out/docs/b.txt").exists()
