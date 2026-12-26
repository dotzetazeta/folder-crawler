"""Read `.7z` archives one file at a time, with the optional package py7zr.

py7zr unpacks an archive from start to end and hands the bytes over as they come.
The readers of this package ask for bytes instead. So py7zr works in a thread, one
piece ahead of the reader, and nothing has to be kept in full.
"""

from __future__ import annotations

import queue
import threading
from collections.abc import Collection
from collections.abc import Iterator
from contextlib import closing
from contextlib import contextmanager
from pathlib import Path
from pathlib import PurePosixPath
from typing import IO

import py7zr
from py7zr.exceptions import PasswordRequired
from py7zr.exceptions import UnsupportedCompressionMethodError
from py7zr.io import Py7zIO
from py7zr.io import WriterFactory

from crawler._archives.limits import ExtractionBudget
from crawler._archives.limits import LimitedReader
from crawler._archives.member import LINK_REASON
from crawler._archives.member import ArchiveMember
from crawler._exceptions import CrawlerError
from crawler._exceptions import DamagedArchiveError
from crawler._exceptions import UnsupportedArchiveError

__all__ = ["SevenZipArchive", "open_seven_zip"]

# How long the thread waits before it looks whether somebody still reads.
_WAIT_SECONDS = 0.1


class _Stopped(Exception):
    """Nobody reads any more."""


# A name starts a file, bytes belong to it, and `None` or an error ends everything.
_Event = str | bytes | BaseException | None


class _Channel:
    """What the thread hands to the reader, one piece at a time."""

    def __init__(self) -> None:
        self._events: queue.Queue[_Event] = queue.Queue(maxsize=1)
        self._is_stopped = threading.Event()
        self._waiting: list[_Event] = []

    def put(self, event: _Event) -> None:
        """Hand over an event; raises `_Stopped` when nobody reads any more."""
        while not self._is_stopped.is_set():
            try:
                self._events.put(event, timeout=_WAIT_SECONDS)
                return
            except queue.Full:
                continue
        raise _Stopped

    def get(self) -> _Event:
        if self._waiting:
            return self._waiting.pop()
        return self._events.get()

    def put_back(self, event: _Event) -> None:
        """Let `get` return this event once more."""
        self._waiting.append(event)

    def stop(self) -> None:
        self._is_stopped.set()


class _Writer(Py7zIO):
    """The place py7zr writes one file to."""

    def __init__(self, channel: _Channel) -> None:
        self._channel = channel
        self._size = 0

    def write(self, s: bytes | bytearray) -> int:
        self._channel.put(bytes(s))
        self._size += len(s)
        return len(s)

    def read(self, size: int | None = None) -> bytes:
        return b""

    def seek(self, offset: int, whence: int = 0) -> int:
        return 0

    def flush(self) -> None:
        pass

    def size(self) -> int:
        return self._size


class _Writers(WriterFactory):
    def __init__(self, channel: _Channel) -> None:
        self._channel = channel

    def create(self, filename: str) -> Py7zIO:
        self._channel.put(filename)
        return _Writer(self._channel)


class _Reader:
    """The bytes of one file, as a stream."""

    def __init__(self, channel: _Channel) -> None:
        self._channel = channel
        self._rest = b""
        self._is_at_end = False

    def read(self, size: int = -1) -> bytes:
        pieces = [self._rest]
        length = len(self._rest)
        while (size < 0 or length < size) and not self._is_at_end:
            event = self._channel.get()
            if isinstance(event, bytes):
                pieces.append(event)
                length += len(event)
                continue
            self._channel.put_back(event)
            self._is_at_end = True
            if isinstance(event, BaseException):
                raise event
        data = b"".join(pieces)
        if size < 0:
            size = len(data)
        self._rest = data[size:]
        return data[:size]

    def close(self) -> None:
        """Pass over what is left of the file."""
        self._rest = b""
        while not self._is_at_end:
            event = self._channel.get()
            if not isinstance(event, bytes):
                self._channel.put_back(event)
                self._is_at_end = True


class SevenZipArchive:
    """An open `.7z` archive: what is in it, and a way to read it once.

    `members` holds its files in stored order and `directories` the names of its
    directories. When several files have the same name, the later ones get a number, so
    that each of them can be asked for.
    """

    def __init__(self, archive: py7zr.SevenZipFile, name: str) -> None:
        self.name = name
        self.directories: list[str] = []
        self._archive = archive
        self._members_by_key = self._rename_members()
        self.members = list(self._members_by_key.values())

    def read(
        self, budget: ExtractionBudget, only: Collection[str] | None = None
    ) -> Iterator[tuple[ArchiveMember, LimitedReader | None]]:
        """Yield each file with a stream of its bytes, and links without one.

        With `only`, the archive is unpacked no further than these names need. A stream
        is valid until the next file is asked for.
        """
        keys: list[str] = []
        for key, member in self._members_by_key.items():
            if only is None or member.name in only:
                keys.append(key)
        if not keys:
            return
        if self._archive.needs_password():
            raise _encrypted(self.name)
        channel = _Channel()
        thread = threading.Thread(
            target=self._unpack, args=(channel, keys), name="crawler-7z", daemon=True
        )
        thread.start()
        try:
            yield from self._read_all(channel, budget)
        finally:
            channel.stop()
            thread.join()

    def _read_all(
        self, channel: _Channel, budget: ExtractionBudget
    ) -> Iterator[tuple[ArchiveMember, LimitedReader | None]]:
        while True:
            event = channel.get()
            if isinstance(event, BaseException):
                raise event
            if not isinstance(event, str):
                return
            member = self._members_by_key[event]
            with closing(_Reader(channel)) as reader:
                if member.readable:
                    yield (
                        member,
                        LimitedReader(reader, budget, member_name=member.name),
                    )
                else:
                    yield member, None

    def _unpack(self, channel: _Channel, keys: Collection[str]) -> None:
        """Unpack the archive into the channel, in a thread."""
        ending: BaseException | None = None
        try:
            self._archive.extract(targets=keys, factory=_Writers(channel))
        except _Stopped:
            return
        except Exception as exc:  # py7zr raises whatever a damaged file leads to.
            ending = _explained(exc, self.name)
        try:
            channel.put(ending)
        except _Stopped:
            return

    def _rename_members(self) -> dict[str, ArchiveMember]:
        """Give each file a plain key as its name, and return what is known of it.

        py7zr refuses the whole archive when one name has a drive or `..` in it, as in
        archives made with full paths. Whoever writes the files checks the real names.
        """
        members: dict[str, ArchiveMember] = {}
        taken: set[str] = set()
        for number, info in enumerate(self._archive.list()):
            if info.is_directory:
                self.directories.append(info.filename)
                continue
            name = _free_name(info.filename, taken)
            taken.add(name)
            key = f"member-{number}"
            self._archive.files.files_list[number]["filename"] = key
            members[key] = ArchiveMember(
                name=name,
                size=info.uncompressed,
                # py7zr calls the time of the last change `creationtime`.
                mtime=info.creationtime.timestamp() if info.creationtime else 0.0,
                compressed_size=None,
                readable=not info.is_symlink,
                reason=LINK_REASON if info.is_symlink else None,
            )
        return members


@contextmanager
def open_seven_zip(archive: Path | IO[bytes], name: str) -> Iterator[SevenZipArchive]:
    """Open a `.7z` archive, a path or a seekable file, called `name` in errors.

    Raise `DamagedArchiveError` or `UnsupportedArchiveError` when that is not possible.
    """
    if isinstance(archive, Path):
        # Given a path, py7zr would unpack parts of the archive at the same time.
        with archive.open("rb") as handle, open_seven_zip(handle, name) as opened:
            yield opened
        return
    try:
        seven_zip = py7zr.SevenZipFile(archive, "r")
        content = SevenZipArchive(seven_zip, name)
    except Exception as exc:  # py7zr raises whatever a damaged file leads to.
        raise _explained(exc, name) from exc
    with closing(seven_zip):
        yield content


def _free_name(name: str, taken: Collection[str]) -> str:
    """Return the name, with a number when an earlier file has the same one.

    The extension stays last, because it says what is in the file.
    """
    free = name
    number = 1
    while free in taken:
        path = PurePosixPath(name)
        free = path.with_name(f"{path.stem}-{number:02}{path.suffix}").as_posix()
        number += 1
    return free


def _explained(exc: Exception, name: str) -> Exception:
    """Return the error to raise for one of py7zr, which has many kinds."""
    if isinstance(exc, (OSError, CrawlerError, MemoryError)):
        return exc
    if isinstance(exc, PasswordRequired):
        return _encrypted(name)
    if isinstance(exc, UnsupportedCompressionMethodError):
        # 7-Zip packs some programs with BCJ2, which py7zr does not know.
        return UnsupportedArchiveError(
            f"{name} has a compression that py7zr cannot read; unpack it with 7-Zip"
        )
    return DamagedArchiveError(
        f"Damaged archive: {name} ({str(exc) or type(exc).__name__})"
    )


def _encrypted(name: str) -> UnsupportedArchiveError:
    return UnsupportedArchiveError(
        f"{name} is encrypted; unpack it with its password in 7-Zip"
    )
