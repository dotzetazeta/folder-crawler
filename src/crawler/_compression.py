"""Create and extract zip, tar.gz and gz files.

Every file is written to a temporary name first and moved into place once it is
complete, so an interrupted run never leaves a truncated archive or a
half-extracted file behind. Extraction refuses members that would land outside
the destination directory and skips links and special files.
"""

from __future__ import annotations

import gzip
import logging
import os
import posixpath
import shutil
import tarfile
import time
import zipfile
from collections.abc import Iterable
from pathlib import Path
from typing import IO
from typing import Literal

from crawler._archives import DEFAULT_EXTRACTION_LIMITS
from crawler._archives import ExtractionBudget
from crawler._archives import ExtractionLimits
from crawler._archives import LimitedReader
from crawler._archives import _zip_unreadable_reason
from crawler._archives import open_zip_member
from crawler._atomic import atomic_path
from crawler._exceptions import UnsafePathError
from crawler._exceptions import UnsupportedArchiveError
from crawler._progress import ProgressMeter
from crawler._scanning import iter_paths
from crawler._scanning import normalize_path

__all__ = [
    "ArchiveFormat",
    "archive_format",
    "compress",
    "compress_gz",
    "compress_tar_gz",
    "compress_zip",
    "decompress_gz",
    "extract",
    "extract_tar_gz",
    "extract_zip",
]

logger = logging.getLogger(__name__)

ArchiveFormat = Literal["zip", "tar.gz", "gz"]
PathLike = str | os.PathLike[str]

_COPY_BUFFER_BYTES = 1024 * 1024


def archive_format(path: PathLike) -> ArchiveFormat:
    """Return the archive format that the file name of `path` asks for.

    Raise `UnsupportedArchiveError` for names that do not end with `.zip`,
    `.tar.gz`, `.tgz` or `.gz`.
    """
    name = Path(path).name.lower()
    if name.endswith(".zip"):
        return "zip"
    if name.endswith((".tar.gz", ".tgz")):
        return "tar.gz"
    if name.endswith(".gz"):
        return "gz"
    raise UnsupportedArchiveError(f"Unsupported archive name: {Path(path).name!r}")


def compress(
    sources: Iterable[PathLike],
    archive: PathLike,
    *,
    root: PathLike | None = None,
    overwrite: bool = False,
    show_progress: bool = False,
) -> str:
    """Compress `sources` into `archive`, choosing the format by its file name.

    Member names are relative to `root` when it is given, and to the parent of
    each source otherwise. A `.gz` archive holds exactly one file. Return the
    archive path.
    """
    source_list = list(sources)
    archive_kind = archive_format(archive)
    if archive_kind == "zip":
        return compress_zip(
            source_list,
            archive,
            root=root,
            overwrite=overwrite,
            show_progress=show_progress,
        )
    if archive_kind == "tar.gz":
        return compress_tar_gz(
            source_list,
            archive,
            root=root,
            overwrite=overwrite,
            show_progress=show_progress,
        )
    if len(source_list) != 1:
        raise ValueError(f"A .gz file holds exactly one file, got {len(source_list)}")
    return compress_gz(source_list[0], archive, overwrite=overwrite)


def extract(
    archive: PathLike,
    destination: PathLike | None = None,
    *,
    overwrite: bool = False,
    show_progress: bool = False,
    limits: ExtractionLimits | None = None,
) -> list[str]:
    """Extract `archive`, choosing the format by its file name.

    Without `destination`, zip and tar.gz archives are extracted next to the
    archive, and a `.gz` file is decompressed next to itself. Zip and tar.gz
    extraction stops with `ExtractionLimitError` past `limits` (default:
    `DEFAULT_EXTRACTION_LIMITS`). Return the paths of the extracted files.
    """
    archive_kind = archive_format(archive)
    if archive_kind == "gz":
        return [decompress_gz(archive, destination, overwrite=overwrite)]

    target_dir = destination if destination is not None else Path(archive).parent
    if archive_kind == "zip":
        return extract_zip(
            archive,
            target_dir,
            overwrite=overwrite,
            show_progress=show_progress,
            limits=limits,
        )
    return extract_tar_gz(
        archive,
        target_dir,
        overwrite=overwrite,
        show_progress=show_progress,
        limits=limits,
    )


def compress_zip(
    sources: Iterable[PathLike],
    archive: PathLike,
    *,
    root: PathLike | None = None,
    overwrite: bool = False,
    show_progress: bool = False,
) -> str:
    """Write the files and directory trees in `sources` into a zip archive.

    Member names are relative to `root` when it is given, and to the parent of
    each source otherwise, so a source is stored under its own name. Directories
    keep their structure, including empty subdirectories. Return the archive
    path.
    """
    archive_path = _prepare_output(archive, overwrite=overwrite)
    members = _collect_members(sources, root=root, exclude=archive_path)
    with (
        atomic_path(archive_path) as temporary,
        zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED) as zip_file,
        ProgressMeter(
            "Compressing", total=len(members), enabled=show_progress
        ) as meter,
    ):
        for path, member_name in meter.track(members):
            zip_file.write(path, member_name)
    logger.info("Wrote %d member(s) to %s", len(members), archive_path.as_posix())
    return archive_path.as_posix()


def compress_tar_gz(
    sources: Iterable[PathLike],
    archive: PathLike,
    *,
    root: PathLike | None = None,
    overwrite: bool = False,
    show_progress: bool = False,
) -> str:
    """Write the files and directory trees in `sources` into a tar.gz archive.

    Member names are relative to `root` when it is given, and to the parent of
    each source otherwise, so a source is stored under its own name. Directories
    keep their structure, including empty subdirectories. Return the archive
    path.
    """
    archive_path = _prepare_output(archive, overwrite=overwrite)
    members = _collect_members(sources, root=root, exclude=archive_path)
    with (
        atomic_path(archive_path) as temporary,
        tarfile.open(temporary, "w:gz") as tar_file,
        ProgressMeter(
            "Compressing", total=len(members), enabled=show_progress
        ) as meter,
    ):
        for path, member_name in meter.track(members):
            tar_file.add(path, arcname=member_name, recursive=False)
    logger.info("Wrote %d member(s) to %s", len(members), archive_path.as_posix())
    return archive_path.as_posix()


def compress_gz(
    source: PathLike, target: PathLike | None = None, *, overwrite: bool = False
) -> str:
    """Compress one file with gzip, by default to `<source>.gz`, keeping the source.

    Return the path of the compressed file.
    """
    source_path = Path(normalize_path(source))
    if not source_path.is_file():
        raise FileNotFoundError(f"Not a file: {source_path.as_posix()}")
    default_target = source_path.with_name(f"{source_path.name}.gz")
    target_path = _prepare_output(target or default_target, overwrite=overwrite)

    with (
        atomic_path(target_path) as temporary,
        source_path.open("rb") as reader,
        gzip.open(temporary, "wb") as writer,
    ):
        shutil.copyfileobj(reader, writer, _COPY_BUFFER_BYTES)
    return target_path.as_posix()


def decompress_gz(
    source: PathLike, target: PathLike | None = None, *, overwrite: bool = False
) -> str:
    """Decompress a gzip file, by default next to it without the `.gz` suffix.

    Return the path of the decompressed file.
    """
    source_path = Path(normalize_path(source))
    if target is None:
        if source_path.suffix.lower() != ".gz":
            raise UnsupportedArchiveError(
                f"Cannot derive a target name from {source_path.name!r}"
            )
        target = source_path.with_suffix("")
    target_path = _prepare_output(target, overwrite=overwrite)

    with (
        atomic_path(target_path) as temporary,
        gzip.open(source_path, "rb") as reader,
        temporary.open("wb") as writer,
    ):
        shutil.copyfileobj(reader, writer, _COPY_BUFFER_BYTES)
    return target_path.as_posix()


def extract_zip(
    archive: PathLike,
    destination: PathLike,
    *,
    overwrite: bool = False,
    show_progress: bool = False,
    limits: ExtractionLimits | None = None,
) -> list[str]:
    """Extract a zip archive into `destination`, which is created when missing.

    Existing files are kept unless `overwrite` is true. Raise `UnsafePathError`
    when a member would land outside `destination`, and `ExtractionLimitError`
    past `limits`. Deflate64 members are unpacked when the optional `inflate64`
    package is installed. Encrypted members and members packed with a method
    that cannot be unpacked are skipped with a logged warning. Return the
    extracted files.
    """
    target_dir = _prepare_destination(destination)
    budget = _budget_for(archive, limits, with_size=False)
    extracted: list[str] = []
    with (
        zipfile.ZipFile(archive) as zip_file,
        ProgressMeter(
            "Extracting", total=len(zip_file.infolist()), enabled=show_progress
        ) as meter,
    ):
        for info in meter.track(zip_file.infolist()):
            target = _member_target(target_dir, info.filename)
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            budget.add_member()
            reason = _zip_unreadable_reason(info)
            if reason is not None:
                logger.warning("Skipping member %s: %s", info.filename, reason)
                continue
            modified = time.mktime((*info.date_time, 0, 0, -1))
            with open_zip_member(zip_file, info) as raw_reader:
                reader = LimitedReader(
                    raw_reader,
                    budget,
                    member_name=info.filename,
                    compressed_size=info.compress_size,
                )
                if _extract_file(reader, target, modified, overwrite=overwrite):
                    extracted.append(target.as_posix())
    return extracted


def extract_tar_gz(
    archive: PathLike,
    destination: PathLike,
    *,
    overwrite: bool = False,
    show_progress: bool = False,
    limits: ExtractionLimits | None = None,
) -> list[str]:
    """Extract a tar.gz archive into `destination`, which is created when missing.

    Existing files are kept unless `overwrite` is true. Links and special files
    are skipped. Raise `UnsafePathError` when a member would land outside
    `destination`, and `ExtractionLimitError` past `limits`. Return the extracted
    files.
    """
    target_dir = _prepare_destination(destination)
    budget = _budget_for(archive, limits, with_size=True)
    extracted: list[str] = []
    with (
        tarfile.open(archive, "r:gz") as tar_file,
        ProgressMeter("Extracting", unit="members", enabled=show_progress) as meter,
    ):
        for member in meter.track(tar_file):
            target = _member_target(target_dir, member.name)
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            budget.add_member()
            raw_reader = tar_file.extractfile(member) if member.isfile() else None
            if raw_reader is None:
                logger.warning("Skipping link or special file %s", member.name)
                continue
            with raw_reader:
                reader = LimitedReader(raw_reader, budget, member_name=member.name)
                if _extract_file(reader, target, member.mtime, overwrite=overwrite):
                    extracted.append(target.as_posix())
    return extracted


def _budget_for(
    archive: PathLike, limits: ExtractionLimits | None, *, with_size: bool
) -> ExtractionBudget:
    """Return the budget of one archive; tar.gz ratios use the archive's size."""
    active_limits = limits if limits is not None else DEFAULT_EXTRACTION_LIMITS
    compressed_size = None
    if with_size:
        compressed_size = Path(archive).stat().st_size
    return ExtractionBudget(
        active_limits, Path(archive).name, compressed_size=compressed_size
    )


def _prepare_output(path: PathLike, *, overwrite: bool) -> Path:
    output_path = Path(normalize_path(path))
    if output_path.exists() and not overwrite:
        raise FileExistsError(f"Already exists: {output_path.as_posix()}")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    return output_path


def _prepare_destination(destination: PathLike) -> Path:
    target_dir = Path(destination).expanduser().resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    return target_dir


def _collect_members(
    sources: Iterable[PathLike], *, root: PathLike | None, exclude: Path
) -> list[tuple[str, str]]:
    """Return `(path, member_name)` for every file and directory to archive."""
    base = normalize_path(root) if root is not None else None
    excluded = exclude.as_posix()
    members: list[tuple[str, str]] = []
    for source in sources:
        source_path = normalize_path(source)
        if not Path(source_path).exists():
            raise FileNotFoundError(f"No such file or directory: {source_path}")
        source_base = base if base is not None else posixpath.dirname(source_path)
        if source_path != source_base:
            members.append((source_path, _member_name(source_path, source_base)))
        if not Path(source_path).is_dir():
            continue
        for path in iter_paths(source_path, include_dirs=True):
            if path != excluded:
                members.append((path, _member_name(path, source_base)))
    return members


def _member_name(path: str, base: str) -> str:
    relative = os.path.relpath(path, base).replace(os.sep, "/")
    if relative.startswith("../") or Path(relative).is_absolute():
        raise ValueError(f"{path} is not below {base}")
    return relative


def _member_target(target_dir: Path, member_name: str) -> Path:
    target = (target_dir / member_name).resolve()
    if not target.is_relative_to(target_dir):
        raise UnsafePathError(f"Unsafe path in archive: {member_name!r}")
    return target


def _extract_file(
    reader: IO[bytes] | LimitedReader, target: Path, modified: float, *, overwrite: bool
) -> bool:
    """Copy one archive member to `target`, returning whether it was written."""
    if target.exists() and not overwrite:
        logger.warning("Skipping (exists): %s", target.as_posix())
        return False

    target.parent.mkdir(parents=True, exist_ok=True)
    with atomic_path(target) as temporary:
        with temporary.open("wb") as writer:
            shutil.copyfileobj(reader, writer, _COPY_BUFFER_BYTES)
        os.utime(temporary, (modified, modified))
    return True
