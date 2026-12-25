"""Decide where the files of an archive or a bundle go, and keep what exists."""

from __future__ import annotations

import gzip
import io
import logging
import os
import shutil
import time
from pathlib import Path
from typing import get_args

from crawler._archives.reader import BinaryReader
from crawler._common.atomic import atomic_path
from crawler._common.changes import IfExists
from crawler._common.inputs import check_choice
from crawler._common.names import UniqueNames
from crawler._exceptions import IncompleteError
from crawler._exceptions import UnsafePathError

__all__ = ["MemberWriter"]

logger = logging.getLogger(__name__)

_COPY_BUFFER_BYTES = 1024 * 1024


class MemberWriter:
    """The files written so far, and the members that could not be written.

    With `if_exists="error"`, a member whose place is taken fails and the others are
    written, because an archive is read from start to end only once.
    """

    def __init__(self, destination: Path, if_exists: IfExists) -> None:
        check_choice("if_exists", if_exists, get_args(IfExists))
        self.destination = destination
        self.if_exists = if_exists
        self.written: list[str] = []
        self.failed: dict[str, str] = {}
        self._names: dict[Path, UniqueNames] = {}

    def write(self, member_name: str, reader: BinaryReader, modified: float) -> None:
        """Copy one member to its place, or record why that was not possible."""
        try:
            target = self.target_for(member_name)
            if target is None:
                return
            with atomic_path(target) as temporary:
                with temporary.open("wb") as writer:
                    shutil.copyfileobj(reader, writer, _COPY_BUFFER_BYTES)
                os.utime(temporary, (modified, modified))
        except gzip.BadGzipFile:
            # An OSError too, but about the archive and not about this file.
            raise
        except OSError as exc:
            self.fail(member_name, str(exc))
            return
        self.written.append(target.as_posix())

    def write_text(self, member_name: str, text: str) -> None:
        """Write a text file to its place, or record why that was not possible."""
        self.write(member_name, io.BytesIO(text.encode()), time.time())

    def make_directory(self, member_name: str) -> None:
        """Create a directory, or record why that was not possible."""
        try:
            self.resolve(member_name).mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self.fail(member_name, str(exc))

    def resolve(self, member_name: str) -> Path:
        """Return the place of a member, raising `UnsafePathError` for one outside."""
        target = (self.destination / member_name).resolve()
        if not target.is_relative_to(self.destination):
            raise UnsafePathError(f"Unsafe path in archive: {member_name!r}")
        return target

    def target_for(self, member_name: str) -> Path | None:
        """Return the path to write a member to, or `None` when it must not be."""
        target = self.resolve(member_name)
        if target.exists():
            if self.if_exists == "skip":
                logger.info("Skipping %s, it exists", target.as_posix())
                return None
            if self.if_exists == "error" or target.is_dir():
                raise FileExistsError(f"{target.as_posix()} exists")
            if self.if_exists == "rename":
                target = self._numbered(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        return target

    def fail(self, member_name: str, reason: str) -> None:
        """Record that a member was not written."""
        logger.warning("Could not write %s: %s", member_name, reason)
        self.failed[member_name] = reason

    def raise_failures(self) -> None:
        """Raise `IncompleteError` when a member could not be written."""
        if self.failed:
            raise IncompleteError("written", self.written, self.failed)

    def _numbered(self, target: Path) -> Path:
        directory = target.parent
        if directory not in self._names:
            self._names[directory] = UniqueNames(directory.as_posix())
        return directory / self._names[directory].reserve(target.name)
