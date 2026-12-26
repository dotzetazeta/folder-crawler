"""Create and extract zip, tar.gz and gz files, and extract 7z files.

Every file is written to a temporary name first and moved into place once it is
complete, so an interrupted run never leaves a truncated archive or a
half-extracted file behind.
"""

from __future__ import annotations

import gzip
import logging
import os
import posixpath
import shutil
import tarfile
import zipfile
from collections.abc import Iterable
from collections.abc import Iterator
from collections.abc import Sequence
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Literal
from typing import get_args

from crawler._archives.limits import DEFAULT_EXTRACTION_LIMITS
from crawler._archives.limits import NO_EXTRACTION_LIMITS
from crawler._archives.limits import ExtractionBudget
from crawler._archives.limits import ExtractionLimits
from crawler._archives.limits import LimitedReader
from crawler._archives.reader import DAMAGE_ERRORS
from crawler._archives.reader import archive_format
from crawler._archives.reader import iter_archive_members
from crawler._archives.reader import open_seven_zip_file
from crawler._archives.zip_members import member_time
from crawler._archives.zip_members import open_zip_member
from crawler._archives.zip_members import unreadable_reason
from crawler._common.atomic import atomic_path
from crawler._common.changes import IfExists
from crawler._common.changes import Outcome
from crawler._common.inputs import PathInput
from crawler._common.inputs import check_choice
from crawler._common.inputs import name_list
from crawler._common.inputs import path_list
from crawler._common.names import UniqueNames
from crawler._common.paths import normalize_path
from crawler._common.progress import ProgressMeter
from crawler._common.sizes import parse_size
from crawler._exceptions import DamagedArchiveError
from crawler._exceptions import IncompleteError
from crawler._exceptions import UnsupportedArchiveError
from crawler._pack.member_writer import MemberWriter
from crawler._remove.paths import remove_paths
from crawler._scan.walk import walk_paths

__all__ = [
    "IfArchiveExists",
    "compress",
    "extract",
    "pack",
]

logger = logging.getLogger(__name__)

IfArchiveExists = Literal["error", "overwrite", "rename"]

_COPY_BUFFER_BYTES = 1024 * 1024


def compress(
    files: Iterable[PathInput],
    archive: PathInput,
    *,
    root: PathInput | None = None,
    if_exists: IfArchiveExists = "error",
    remove_originals: bool = False,
    dry_run: bool = False,
    show_progress: bool = False,
) -> str:
    """Pack files and folders into one archive and return its path.

    The name of `archive` picks the format: `.zip`, `.tar.gz`, `.tgz`, or `.gz` for a
    single file. Each file or folder is stored under its own name, or relative to `root`
    when that is given. An existing archive raises `FileExistsError`; `if_exists` can be
    `"overwrite"` or `"rename"` instead.

    `remove_originals` deletes the files after the archive was read back and compared
    with them. Raise `IncompleteError` when some had to stay.
    """
    members = _collect_members(files, root=root, exclude=normalize_path(archive))
    return pack(
        members,
        archive,
        if_exists=if_exists,
        remove_originals=remove_originals,
        dry_run=dry_run,
        show_progress=show_progress,
    )


def pack(
    members: Sequence[tuple[str, str]],
    archive: PathInput,
    *,
    if_exists: IfArchiveExists,
    remove_originals: bool,
    dry_run: bool,
    show_progress: bool,
) -> str:
    """Write `members`, pairs of path and name in the archive, into `archive`."""
    archive_kind = archive_format(archive)
    if archive_kind not in _WRITERS:
        raise UnsupportedArchiveError(
            f"A .{archive_kind} file can only be read; use .zip or .tar.gz"
        )
    if not members:
        raise ValueError(f"No files to put into {normalize_path(archive)}")
    if archive_kind == "gz" and (len(members) > 1 or Path(members[0][0]).is_dir()):
        raise ValueError(f"A .gz file holds one file, not {len(members)}; use .tar.gz")
    archive_path = _free_archive_path(archive, if_exists)
    if dry_run:
        logger.info("Would put %d member(s) into %s", len(members), archive_path)
        return archive_path.as_posix()

    archive_path.parent.mkdir(parents=True, exist_ok=True)
    with (
        atomic_path(archive_path) as temporary,
        ProgressMeter(
            "Compressing", total=len(members), enabled=show_progress
        ) as meter,
    ):
        _WRITERS[archive_kind](temporary, meter.track(members))
    logger.info("Wrote %d member(s) to %s", len(members), archive_path)
    if remove_originals:
        _remove_originals(members, archive_path, show_progress=show_progress)
    return archive_path.as_posix()


def extract(
    archive: PathInput,
    destination: PathInput | None = None,
    *,
    members: Iterable[str] | None = None,
    if_exists: IfExists = "error",
    max_size: int | str | None = None,
    limits: bool | ExtractionLimits = True,
    show_progress: bool = False,
) -> list[str]:
    """Unpack a `.zip`, `.tar.gz`, `.tgz`, `.gz` or `.7z` file and return the new paths.

    A `.7z` file needs the extra `7z`: `pip install "folder-crawler[7z]"`.

    The files go into the folder `destination`, or next to the archive without one.
    `members` picks files by their name in the archive. Files that exist already,
    encrypted members and the like are left out, and `IncompleteError` lists them
    after the others were written; `if_exists` can be `"skip"`, `"overwrite"` or
    `"rename"`.

    Reading stops with `ExtractionLimitError` past 16 GB, 100,000 files or a
    compression of 200 to 1, which stops zip bombs. `max_size="50 GB"` allows more and
    `limits=False` anything. Raise `DamagedArchiveError` for a damaged archive and
    `UnsafePathError` for a member that would land outside `destination`.
    """
    archive_kind = archive_format(archive)
    source = Path(normalize_path(archive))
    target_dir = source.parent
    if destination is not None:
        target_dir = Path(destination).expanduser().resolve()
    wanted = None if members is None else set(name_list(members))
    writer = MemberWriter(target_dir, if_exists)
    budget = ExtractionBudget(
        _choose_limits(limits, max_size),
        source.name,
        # A zip file knows the packed size of each member, the others only the total.
        compressed_size=None if archive_kind == "zip" else source.stat().st_size,
    )
    reader = _Extraction(source, writer, budget, wanted, show_progress)
    with damage_reported(source):
        if archive_kind == "zip":
            reader.read_zip()
        elif archive_kind == "tar.gz":
            reader.read_tar()
        elif archive_kind == "7z":
            reader.read_seven_zip()
        else:
            reader.read_gz()
    for name in sorted(reader.missing):
        writer.fail(name, "not in the archive")
    writer.raise_failures()
    return writer.written


class _Extraction:
    """One pass through an archive that hands its members to a `MemberWriter`."""

    def __init__(
        self,
        archive: Path,
        writer: MemberWriter,
        budget: ExtractionBudget,
        wanted: set[str] | None,
        show_progress: bool,
    ) -> None:
        self._archive = archive
        self._writer = writer
        self._budget = budget
        self._wanted = wanted
        self._show_progress = show_progress
        self.missing: set[str] = set(wanted or ())

    def read_zip(self) -> None:
        """Extract the members of a zip file."""
        with zipfile.ZipFile(self._archive) as zip_file:
            infos = zip_file.infolist()
            with self._meter(total=len(infos)) as meter:
                for info in meter.track(infos):
                    if self._is_wanted(info.filename, is_directory=info.is_dir()):
                        self._read_zip_member(zip_file, info)

    def read_tar(self) -> None:
        """Extract the members of a tar.gz file. Links are only logged."""
        with (
            gzip.open(self._archive, "rb") as unpacked,
            tarfile.open(fileobj=unpacked, mode="r:") as tar_file,
            self._meter() as meter,
        ):
            for info in meter.track(tar_file):
                if not self._is_wanted(info.name, is_directory=info.isdir()):
                    continue
                self._writer.resolve(info.name)
                raw_reader = tar_file.extractfile(info) if info.isfile() else None
                if raw_reader is None:
                    logger.warning("Leaving out link or special file %s", info.name)
                    continue
                with raw_reader:
                    reader = LimitedReader(
                        raw_reader, self._budget, member_name=info.name
                    )
                    self._writer.write(info.name, reader, info.mtime)
            # The checksum comes last, after padding that tarfile does not read.
            rest = LimitedReader(unpacked, self._budget, member_name=self._archive.name)
            while rest.read(_COPY_BUFFER_BYTES):
                pass

    def read_gz(self) -> None:
        """Decompress a gz file, which holds one file without a name."""
        name = self._archive.name[: -len(".gz")]
        if not self._is_wanted(name, is_directory=False):
            return
        with gzip.open(self._archive, "rb") as raw_reader:
            reader = LimitedReader(raw_reader, self._budget, member_name=name)
            self._writer.write(name, reader, self._archive.stat().st_mtime)

    def read_seven_zip(self) -> None:
        """Extract the members of a 7z file. Links are only logged."""
        with open_seven_zip_file(self._archive) as content:
            for directory in content.directories:
                self._is_wanted(directory, is_directory=True)
            wanted: set[str] = set()
            for member in content.members:
                if self._is_wanted(member.name, is_directory=False):
                    self._writer.resolve(member.name)
                    wanted.add(member.name)
            with self._meter(total=len(wanted)) as meter:
                for member, reader in meter.track(content.read(self._budget, wanted)):
                    if reader is None:
                        logger.warning("Leaving out link %s", member.name)
                        continue
                    self._writer.write(member.name, reader, member.mtime)

    def _read_zip_member(
        self, zip_file: zipfile.ZipFile, info: zipfile.ZipInfo
    ) -> None:
        self._writer.resolve(info.filename)
        reason = unreadable_reason(info)
        if reason is not None:
            self._writer.fail(info.filename, reason)
            return
        with open_zip_member(zip_file, info) as raw_reader:
            reader = LimitedReader(
                raw_reader,
                self._budget,
                member_name=info.filename,
                compressed_size=info.compress_size,
            )
            self._writer.write(info.filename, reader, member_time(info))

    def _is_wanted(self, name: str, *, is_directory: bool) -> bool:
        """Return whether to write a member, and create it when it is a directory."""
        if is_directory:
            if self._wanted is None:
                self._writer.make_directory(name)
            return False
        self._budget.add_member()
        self.missing.discard(name)
        return self._wanted is None or name in self._wanted

    def _meter(self, *, total: int | None = None) -> ProgressMeter:
        return ProgressMeter("Extracting", total=total, enabled=self._show_progress)


@contextmanager
def damage_reported(archive: Path) -> Iterator[None]:
    """Turn the errors of a damaged archive into `DamagedArchiveError`."""
    try:
        yield
    except DAMAGE_ERRORS as exc:
        raise DamagedArchiveError(
            f"Damaged archive: {archive.as_posix()} ({exc})"
        ) from exc


def _choose_limits(
    limits: bool | ExtractionLimits, max_size: int | str | None
) -> ExtractionLimits:
    if isinstance(limits, ExtractionLimits):
        chosen = limits
    elif limits:
        chosen = DEFAULT_EXTRACTION_LIMITS
    else:
        chosen = NO_EXTRACTION_LIMITS
    if max_size is None:
        return chosen
    return replace(chosen, max_total_bytes=parse_size(max_size, argument="max_size"))


def _free_archive_path(archive: PathInput, if_exists: IfArchiveExists) -> Path:
    check_choice("if_exists", if_exists, get_args(IfArchiveExists))
    path = Path(normalize_path(archive))
    if not path.exists() or if_exists == "overwrite":
        return path
    if if_exists == "rename":
        return path.with_name(UniqueNames(path.parent.as_posix()).reserve(path.name))
    raise FileExistsError(
        f"{path.as_posix()} exists; choose if_exists 'overwrite' or 'rename'"
    )


def _write_zip(target: Path, members: Iterable[tuple[str, str]]) -> None:
    with zipfile.ZipFile(
        target,
        "w",
        compression=zipfile.ZIP_DEFLATED,
        # Zip cannot store dates before 1980; such files get 1980-01-01.
        strict_timestamps=False,
    ) as zip_file:
        for path, name in members:
            zip_file.write(path, name)


def _write_tar_gz(target: Path, members: Iterable[tuple[str, str]]) -> None:
    with tarfile.open(target, "w:gz") as tar_file:
        for path, name in members:
            tar_file.add(path, arcname=name, recursive=False)


def _write_gz(target: Path, members: Iterable[tuple[str, str]]) -> None:
    for path, _ in members:
        with open(path, "rb") as reader, gzip.open(target, "wb") as writer:
            shutil.copyfileobj(reader, writer, _COPY_BUFFER_BYTES)


_WRITERS = {"zip": _write_zip, "tar.gz": _write_tar_gz, "gz": _write_gz}


def _collect_members(
    files: Iterable[PathInput], *, root: PathInput | None, exclude: str
) -> list[tuple[str, str]]:
    """Return the path and the name in the archive of every file and directory.

    A file reached twice, such as a directory and a file in it, is stored once.
    Raise `ValueError` when two files would get the same name in the archive, where
    extracting could only restore one of them.
    """
    base = normalize_path(root) if root is not None else None
    members: dict[str, str] = {}
    for source in path_list(files):
        if not os.path.exists(source):
            raise FileNotFoundError(f"No such file or directory: {source}")
        source_base = base if base is not None else posixpath.dirname(source)
        found = [source]
        if os.path.isdir(source):
            found.extend(walk_paths(source, include_dirs=True))
        for path in found:
            # The archive itself may lie in a folder that is packed.
            if path not in (exclude, source_base):
                add_member(members, path, _member_name(path, source_base))
    return [(path, name) for name, path in members.items()]


def add_member(members: dict[str, str], path: str, name: str) -> None:
    """Add a path under its `name`, raising `ValueError` when another one has it."""
    known = members.setdefault(name, path)
    if known == path or (os.path.isdir(known) and os.path.isdir(path)):
        return
    raise ValueError(
        f"{known} and {path} would both be stored as {name!r}; "
        "pass a root that contains both"
    )


def _member_name(path: str, base: str) -> str:
    relative = os.path.relpath(path, base).replace(os.sep, "/")
    if relative.startswith("../") or os.path.isabs(relative):
        raise ValueError(f"{path} is not below {base}")
    return relative


def _remove_originals(
    members: Sequence[tuple[str, str]], archive: Path, *, show_progress: bool
) -> None:
    """Delete the packed files whose content in the archive is the same."""
    intact = _find_intact(members, archive, show_progress=show_progress)
    outcome = Outcome()
    remove_paths(intact, outcome, show_progress=show_progress)
    failed = dict(outcome.failed)
    folders: list[str] = []
    for path, _ in members:
        if os.path.isdir(path):
            folders.append(path)
        elif os.path.lexists(path) and path not in failed:
            failed[path] = "kept, it is not the same in the archive"
    for folder in sorted(folders, key=len, reverse=True):
        try:
            os.rmdir(folder)
        except OSError as exc:
            failed[folder] = str(exc)
    if failed:
        raise IncompleteError("removed after packing", archive.as_posix(), failed)


def _find_intact(
    members: Sequence[tuple[str, str]], archive: Path, *, show_progress: bool
) -> list[str]:
    """Return the packed files that have the same content in `archive`."""
    paths_by_name = {name: path for path, name in members}
    if archive_format(archive) == "gz":
        paths_by_name = {archive.name[: -len(".gz")]: members[0][0]}
    intact: list[str] = []
    with (
        damage_reported(archive),
        ProgressMeter("Checking", total=len(members), enabled=show_progress) as meter,
    ):
        contents = iter_archive_members(archive, limits=NO_EXTRACTION_LIMITS)
        for member, reader in meter.track(contents):
            path = paths_by_name.get(member.name)
            if path is not None and reader is not None and _is_equal(path, reader):
                intact.append(path)
    return intact


def _is_equal(path: str, reader: LimitedReader) -> bool:
    """Return whether the file `path` holds the bytes of `reader`."""
    try:
        with open(path, "rb") as original:
            while chunk := reader.read(_COPY_BUFFER_BYTES):
                if original.read(len(chunk)) != chunk:
                    return False
            return not original.read(1)
    except OSError:
        return False
