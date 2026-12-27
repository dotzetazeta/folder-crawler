"""Read archive members as streams, within limits that stop zip bombs.

`iter_archive_members` walks the files of a zip, tar.gz, gz or 7z archive without
writing anything to disk, so callers can hash, filter or copy members one at a time.
Reading `.7z` files needs the optional package py7zr, the extra `7z`.
"""

from __future__ import annotations

import gzip
import importlib.util
import os
import tarfile
import time
import zipfile
import zlib
from collections.abc import Collection
from collections.abc import Iterator
from contextlib import AbstractContextManager
from pathlib import Path
from typing import IO
from typing import TYPE_CHECKING
from typing import Literal

from crawler._archives.limits import DEFAULT_EXTRACTION_LIMITS
from crawler._archives.limits import ExtractionBudget
from crawler._archives.limits import ExtractionLimits
from crawler._archives.limits import LimitedReader
from crawler._archives.member import LINK_REASON
from crawler._archives.member import ArchiveMember
from crawler._archives.zip_members import member_time
from crawler._archives.zip_members import open_zip_member
from crawler._archives.zip_members import unreadable_reason
from crawler._exceptions import MissingPackageError
from crawler._exceptions import UnsupportedArchiveError

if TYPE_CHECKING:
    from crawler._archives.seven_zip import SevenZipArchive

__all__ = [
    "DAMAGE_ERRORS",
    "ArchiveFormat",
    "archive_format",
    "is_archive_name",
    "iter_archive_members",
    "list_archive_members",
    "open_seven_zip_file",
]

ArchiveFormat = Literal["zip", "tar.gz", "gz", "7z"]
PathLike = str | os.PathLike[str]

# What the standard library raises for an archive that is cut off or corrupt.
DAMAGE_ERRORS = (
    EOFError,
    gzip.BadGzipFile,
    tarfile.TarError,
    zipfile.BadZipFile,
    zlib.error,
)


def archive_format(path: PathLike) -> ArchiveFormat:
    """Return the archive format that the file name of `path` asks for.

    Raise `UnsupportedArchiveError` for names that do not end with `.zip`,
    `.tar.gz`, `.tgz`, `.gz` or `.7z`. A `.7z` file can be read and not written.
    """
    name = Path(path).name.lower()
    if name.endswith(".zip"):
        return "zip"
    if name.endswith((".tar.gz", ".tgz")):
        return "tar.gz"
    if name.endswith(".gz"):
        return "gz"
    if name.endswith(".7z"):
        return "7z"
    raise UnsupportedArchiveError(f"Unsupported archive name: {Path(path).name!r}")


def is_archive_name(name: str) -> bool:
    """Return whether `iter_archive_members` can read a file with this name.

    It ends with `.zip`, `.tar.gz`, `.tgz` or `.gz`. A name that ends with `.7z` counts
    when py7zr is installed, which comes with the extra `7z`.
    """
    lowered = name.lower()
    if lowered.endswith(".7z"):
        return importlib.util.find_spec("py7zr") is not None
    if lowered.endswith((".zip", ".tgz", ".gz")):
        return True
    return False


def iter_archive_members(
    archive: PathLike | IO[bytes],
    *,
    name: str | None = None,
    limits: ExtractionLimits | None = None,
    only: Collection[str] | None = None,
) -> Iterator[tuple[ArchiveMember, LimitedReader | None]]:
    """Yield every file of a zip, tar.gz, gz or 7z archive with a stream of its bytes.

    `archive` is a path or an open binary file. The format follows `name`, or the
    file name of `archive` when `name` is not given. Directories are left out.
    Members that cannot be read (encrypted zip members, links and special files
    in tar and 7z archives) are yielded with `None` instead of a reader. A reader is
    only valid until the next member is requested. Reading past `limits` (by
    default `DEFAULT_EXTRACTION_LIMITS`) raises `ExtractionLimitError`. A zip or 7z
    archive given as a file object must be seekable.

    `only` holds the names of the members to yield. A `.7z` file is then unpacked no
    further than they need.

    Damaged zip, tar.gz and gz files raise the errors of the standard library. A `.7z`
    file raises `DamagedArchiveError`, `UnsupportedArchiveError` when encrypted, and
    `MissingPackageError` without py7zr.
    """
    if isinstance(only, str):
        only = [only]
    archive_name = _archive_name(archive, name)
    active_limits = limits if limits is not None else DEFAULT_EXTRACTION_LIMITS
    lowered = archive_name.lower()
    if lowered.endswith(".zip"):
        yield from _iter_zip(archive, archive_name, active_limits, only)
    elif lowered.endswith((".tar.gz", ".tgz")):
        yield from _iter_tar_gz(archive, archive_name, active_limits, only)
    elif lowered.endswith(".gz"):
        yield from _iter_gz(archive, archive_name, active_limits, only)
    elif lowered.endswith(".7z"):
        yield from _iter_seven_zip(archive, archive_name, active_limits, only)
    else:
        raise UnsupportedArchiveError(f"Unsupported archive name: {archive_name!r}")


def list_archive_members(archive: PathLike) -> Iterator[ArchiveMember]:
    """Yield what is known of every file of an archive, without reading the files."""
    if not Path(archive).name.lower().endswith(".7z"):
        for member, _ in iter_archive_members(archive):
            yield member
        return
    # The list is in one place, so that nothing has to be unpacked.
    with open_seven_zip_file(archive) as content:
        yield from content.members


def open_seven_zip_file(
    archive: PathLike | IO[bytes], name: str | None = None
) -> AbstractContextManager[SevenZipArchive]:
    """Open a `.7z` file, raising `MissingPackageError` when py7zr is not installed."""
    try:
        # py7zr takes a while to import, and only `.7z` files need it.
        from crawler._archives.seven_zip import open_seven_zip
    except ImportError as exc:
        raise MissingPackageError(
            'Reading .7z files needs py7zr; pip install "folder-crawler[7z]"'
        ) from exc
    if isinstance(archive, (str, os.PathLike)):
        archive = Path(archive)
    return open_seven_zip(archive, _archive_name(archive, name))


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
    archive: PathLike | IO[bytes],
    archive_name: str,
    limits: ExtractionLimits,
    only: Collection[str] | None,
) -> Iterator[tuple[ArchiveMember, LimitedReader | None]]:
    budget = ExtractionBudget(limits, archive_name)
    with zipfile.ZipFile(archive) as zip_file:
        for info in zip_file.infolist():
            if info.is_dir():
                continue
            budget.add_member()
            if only is not None and info.filename not in only:
                continue
            reason = unreadable_reason(info)
            member = ArchiveMember(
                name=info.filename,
                size=info.file_size,
                mtime=member_time(info),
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
    archive: PathLike | IO[bytes],
    archive_name: str,
    limits: ExtractionLimits,
    only: Collection[str] | None,
) -> Iterator[tuple[ArchiveMember, LimitedReader | None]]:
    budget = ExtractionBudget(
        limits, archive_name, compressed_size=_compressed_size_of(archive)
    )
    with _open_tar_stream(archive) as tar_file:
        for info in tar_file:
            if info.isdir():
                continue
            budget.add_member()
            if only is not None and info.name not in only:
                continue
            member = ArchiveMember(
                name=info.name,
                size=info.size,
                mtime=float(info.mtime),
                compressed_size=None,
                readable=info.isfile(),
                reason=None if info.isfile() else LINK_REASON,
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
    archive: PathLike | IO[bytes],
    archive_name: str,
    limits: ExtractionLimits,
    only: Collection[str] | None,
) -> Iterator[tuple[ArchiveMember, LimitedReader | None]]:
    compressed_size = _compressed_size_of(archive)
    budget = ExtractionBudget(limits, archive_name, compressed_size=compressed_size)
    budget.add_member()
    if only is not None and archive_name[: -len(".gz")] not in only:
        return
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


def _iter_seven_zip(
    archive: PathLike | IO[bytes],
    archive_name: str,
    limits: ExtractionLimits,
    only: Collection[str] | None,
) -> Iterator[tuple[ArchiveMember, LimitedReader | None]]:
    budget = ExtractionBudget(
        limits, archive_name, compressed_size=_compressed_size_of(archive)
    )
    with open_seven_zip_file(archive, archive_name) as content:
        for _ in content.members:
            budget.add_member()
        yield from content.read(budget, only)
