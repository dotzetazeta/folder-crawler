"""Read archive members as streams, within limits that stop zip bombs.

`iter_archive_members` walks the files of a zip, tar.gz or gz archive without
writing anything to disk, so callers can hash, filter or copy members one at a
time. `ExtractionLimits` bounds what any archive may produce. The limits are
checked against the bytes actually read, never against the sizes an archive
header claims, so a forged header cannot get past them.
"""

from __future__ import annotations

import gzip
import os
import tarfile
import time
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import IO
from typing import Protocol

from crawler._deflate64 import ZIP_DEFLATE64
from crawler._deflate64 import Deflate64Reader
from crawler._deflate64 import has_deflate64
from crawler._exceptions import ExtractionLimitError
from crawler._exceptions import UnsupportedArchiveError

__all__ = [
    "DEFAULT_EXTRACTION_LIMITS",
    "NO_EXTRACTION_LIMITS",
    "ArchiveMember",
    "ExtractionBudget",
    "ExtractionLimits",
    "LimitedReader",
    "is_archive_name",
    "iter_archive_members",
]

PathLike = str | os.PathLike[str]

_MIB = 1024 * 1024
_GIB = 1024 * _MIB

_ZIP_ENCRYPTED_FLAG = 0x1
_ZIP_METHODS_WITHOUT_MODULE = frozenset({zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED})
# Methods Python can unpack when the module is there: bzip2, LZMA, Zstandard.
_ZIP_METHOD_MODULES: dict[int, str] = {12: "bz2", 14: "lzma", 93: "compression.zstd"}
_ZIP_METHOD_NAMES: dict[int, str] = {
    1: "Shrink",
    6: "Implode",
    9: "Deflate64",
    12: "bzip2",
    14: "LZMA",
    93: "Zstandard",
    95: "XZ",
    98: "PPMd",
    99: "AES encryption",
}


@dataclass(frozen=True)
class ExtractionLimits:
    """Bounds on what one archive may produce when it is read or extracted.

    `max_total_bytes` caps the uncompressed bytes of the whole archive,
    `max_members` the number of members, and `max_ratio` the ratio of
    uncompressed to compressed bytes. The ratio is only checked once more than
    `ratio_floor_bytes` have been read, because small files legitimately compress
    very well. `None` turns a limit off.
    """

    max_total_bytes: int | None = 16 * _GIB
    max_members: int | None = 100_000
    max_ratio: float | None = 200.0
    ratio_floor_bytes: int = 16 * _MIB


DEFAULT_EXTRACTION_LIMITS = ExtractionLimits()
NO_EXTRACTION_LIMITS = ExtractionLimits(
    max_total_bytes=None, max_members=None, max_ratio=None
)


@dataclass(frozen=True)
class ArchiveMember:
    """One file inside an archive.

    `name` is the member name as stored, with `/` separators. `size` is the
    uncompressed size the archive header claims, or `None` when the format does
    not record it (`.gz`). `compressed_size` is `None` when unknown. `readable`
    is false for encrypted members, zip members packed with a compression method
    Python cannot unpack (such as Deflate64), links and special files, which are
    yielded without a reader; `reason` then says why.
    """

    name: str
    size: int | None
    mtime: float
    compressed_size: int | None
    readable: bool = True
    reason: str | None = None


class BinaryReader(Protocol):
    """A binary stream that can be read and closed."""

    def read(self, size: int = -1, /) -> bytes: ...

    def close(self) -> None: ...


class ExtractionBudget:
    """Count the members and bytes read from one archive against its limits."""

    def __init__(
        self,
        limits: ExtractionLimits,
        archive_name: str,
        *,
        compressed_size: int | None = None,
    ) -> None:
        self.limits = limits
        self.archive_name = archive_name
        self.compressed_size = compressed_size
        self.members = 0
        self.total_bytes = 0

    def add_member(self) -> None:
        """Record one more member, raising `ExtractionLimitError` past the limit."""
        self.members += 1
        max_members = self.limits.max_members
        if max_members is not None and self.members > max_members:
            raise ExtractionLimitError(
                f"{self.archive_name}: more than {max_members:,} members"
            )

    def add_bytes(self, count: int) -> None:
        """Record `count` more bytes read, raising past the size or ratio limit."""
        self.total_bytes += count
        max_total = self.limits.max_total_bytes
        if max_total is not None and self.total_bytes > max_total:
            raise ExtractionLimitError(
                f"{self.archive_name}: more than {max_total:,} uncompressed bytes"
            )
        _check_ratio(
            self.limits,
            self.total_bytes,
            self.compressed_size,
            self.archive_name,
        )


class LimitedReader:
    """A read-only binary stream that enforces an `ExtractionBudget`.

    Every read is counted against the budget of the whole archive, and against
    the member's own compression ratio when `compressed_size` is known.
    `bytes_read` is the number of bytes this member produced so far.
    """

    def __init__(
        self,
        reader: BinaryReader,
        budget: ExtractionBudget,
        *,
        member_name: str,
        compressed_size: int | None = None,
    ) -> None:
        self._reader = reader
        self._budget = budget
        self._member_name = member_name
        self._compressed_size = compressed_size
        self.bytes_read = 0

    def read(self, size: int = -1) -> bytes:
        data = self._reader.read(size)
        count = len(data)
        if count:
            self.bytes_read += count
            self._budget.add_bytes(count)
            _check_ratio(
                self._budget.limits,
                self.bytes_read,
                self._compressed_size,
                f"{self._budget.archive_name}!/{self._member_name}",
            )
        return data

    def readable(self) -> bool:
        return True

    def close(self) -> None:
        self._reader.close()

    def __enter__(self) -> LimitedReader:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()


def is_archive_name(name: str) -> bool:
    """Return whether `name` ends with `.zip`, `.tar.gz`, `.tgz` or `.gz`."""
    lowered = name.lower()
    if lowered.endswith((".zip", ".tgz", ".gz")):
        return True
    return False


def iter_archive_members(
    archive: PathLike | IO[bytes],
    *,
    name: str | None = None,
    limits: ExtractionLimits | None = None,
) -> Iterator[tuple[ArchiveMember, LimitedReader | None]]:
    """Yield every file of a zip, tar.gz or gz archive with a stream of its bytes.

    `archive` is a path or an open binary file. The format follows `name`, or the
    file name of `archive` when `name` is not given. Directories are left out.
    Members that cannot be read (encrypted zip members, links and special files
    in tar archives) are yielded with `None` instead of a reader. A reader is
    only valid until the next member is requested. Reading past `limits` (by
    default `DEFAULT_EXTRACTION_LIMITS`) raises `ExtractionLimitError`. A zip
    archive given as a file object must be seekable.
    """
    archive_name = _archive_name(archive, name)
    active_limits = limits if limits is not None else DEFAULT_EXTRACTION_LIMITS
    lowered = archive_name.lower()
    if lowered.endswith(".zip"):
        yield from _iter_zip(archive, archive_name, active_limits)
    elif lowered.endswith((".tar.gz", ".tgz")):
        yield from _iter_tar_gz(archive, archive_name, active_limits)
    elif lowered.endswith(".gz"):
        yield from _iter_gz(archive, archive_name, active_limits)
    else:
        raise UnsupportedArchiveError(f"Unsupported archive name: {archive_name!r}")


def _archive_name(archive: PathLike | IO[bytes], name: str | None) -> str:
    if name is not None:
        return name
    if isinstance(archive, (str, os.PathLike)):
        return Path(archive).name
    file_name = getattr(archive, "name", None)
    if isinstance(file_name, str):
        return Path(file_name).name
    raise ValueError("Give name= for an archive passed as a file object")


def _compressed_size_of(archive: PathLike | IO[bytes]) -> int | None:
    if isinstance(archive, (str, os.PathLike)):
        return Path(archive).stat().st_size
    return None


def _iter_zip(
    archive: PathLike | IO[bytes], archive_name: str, limits: ExtractionLimits
) -> Iterator[tuple[ArchiveMember, LimitedReader | None]]:
    budget = ExtractionBudget(limits, archive_name)
    with zipfile.ZipFile(archive) as zip_file:
        for info in zip_file.infolist():
            if info.is_dir():
                continue
            budget.add_member()
            reason = _zip_unreadable_reason(info)
            member = ArchiveMember(
                name=info.filename,
                size=info.file_size,
                mtime=_zip_mtime(info),
                compressed_size=info.compress_size,
                readable=reason is None,
                reason=reason,
            )
            if reason is not None:
                yield member, None
                continue
            with open_zip_member(zip_file, info) as raw_reader:
                yield member, LimitedReader(
                    raw_reader,
                    budget,
                    member_name=info.filename,
                    compressed_size=info.compress_size,
                )


def _iter_tar_gz(
    archive: PathLike | IO[bytes], archive_name: str, limits: ExtractionLimits
) -> Iterator[tuple[ArchiveMember, LimitedReader | None]]:
    budget = ExtractionBudget(
        limits, archive_name, compressed_size=_compressed_size_of(archive)
    )
    with _open_tar_stream(archive) as tar_file:
        for info in tar_file:
            if info.isdir():
                continue
            budget.add_member()
            member = ArchiveMember(
                name=info.name,
                size=info.size,
                mtime=float(info.mtime),
                compressed_size=None,
                readable=info.isfile(),
                reason=None if info.isfile() else "link or special file",
            )
            raw_reader = tar_file.extractfile(info) if info.isfile() else None
            if raw_reader is None:
                yield member, None
                continue
            with raw_reader:
                yield member, LimitedReader(raw_reader, budget, member_name=info.name)


def _open_tar_stream(archive: PathLike | IO[bytes]) -> tarfile.TarFile:
    """Open a tar.gz archive for one pass from start to end."""
    if isinstance(archive, (str, os.PathLike)):
        return tarfile.open(archive, mode="r|gz")
    return tarfile.open(fileobj=archive, mode="r|gz")


def _iter_gz(
    archive: PathLike | IO[bytes], archive_name: str, limits: ExtractionLimits
) -> Iterator[tuple[ArchiveMember, LimitedReader | None]]:
    compressed_size = _compressed_size_of(archive)
    budget = ExtractionBudget(limits, archive_name, compressed_size=compressed_size)
    budget.add_member()
    if isinstance(archive, (str, os.PathLike)):
        mtime = Path(archive).stat().st_mtime
    else:
        mtime = time.time()
    member = ArchiveMember(
        name=archive_name[: -len(".gz")],
        size=None,
        mtime=mtime,
        compressed_size=compressed_size,
    )
    with gzip.open(archive, "rb") as raw_reader:
        yield member, LimitedReader(
            raw_reader,
            budget,
            member_name=member.name,
            compressed_size=compressed_size,
        )


def _zip_unreadable_reason(info: zipfile.ZipInfo) -> str | None:
    """Return why a zip member cannot be read, or `None` if it can.

    Encrypted members cannot be read without a password, and members packed
    with a method Python's zipfile does not support (PPMd, Implode, ...) or
    whose module is missing cannot be unpacked at all. Deflate64, which
    Windows uses for large zip files, needs the optional `inflate64` package.
    """
    if info.flag_bits & _ZIP_ENCRYPTED_FLAG:
        return "encrypted"
    method = info.compress_type
    if method in _ZIP_METHODS_WITHOUT_MODULE:
        return None
    if method == ZIP_DEFLATE64 and has_deflate64():
        return None
    module = _ZIP_METHOD_MODULES.get(method)
    if module is not None and _has_module(module):
        return None
    name = _ZIP_METHOD_NAMES.get(method, f"method {method}")
    return f"compression {name} is not supported; unpack it with 7-Zip"


def open_zip_member(
    zip_file: zipfile.ZipFile, info: zipfile.ZipInfo
) -> IO[bytes] | Deflate64Reader:
    """Open a member of a zip file, also one packed with Deflate64."""
    if info.compress_type != ZIP_DEFLATE64:
        return zip_file.open(info)
    stream = zip_file.fp
    if stream is None:
        raise zipfile.BadZipFile("the zip file is closed")
    return Deflate64Reader(stream, info)


def _has_module(name: str) -> bool:
    try:
        __import__(name)
    except ImportError:
        return False
    return True


def _zip_mtime(info: zipfile.ZipInfo) -> float:
    try:
        return time.mktime((*info.date_time, 0, 0, -1))
    except (OverflowError, ValueError):
        return 0.0


def _check_ratio(
    limits: ExtractionLimits,
    bytes_read: int,
    compressed_size: int | None,
    label: str,
) -> None:
    max_ratio = limits.max_ratio
    if max_ratio is None or compressed_size is None:
        return
    if bytes_read <= limits.ratio_floor_bytes:
        return
    if bytes_read > max_ratio * max(compressed_size, 1):
        raise ExtractionLimitError(
            f"{label}: compression ratio above {max_ratio:g} to 1"
        )
