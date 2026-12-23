"""Read zip members packed with Deflate64.

Windows Explorer packs large zip files with Deflate64 (compression method 9),
which Python's `zipfile` cannot unpack. With the optional `inflate64` package
installed (`pip install folder-crawler[deflate64]`), such members are read here: the
compressed bytes are taken from the archive as they are and inflated as a
stream, and the CRC of the result is checked at the end.
"""

from __future__ import annotations

import importlib.util
import struct
import zipfile
import zlib
from typing import IO

__all__ = ["ZIP_DEFLATE64", "Deflate64Reader", "has_deflate64"]

ZIP_DEFLATE64 = 9

_LOCAL_HEADER = struct.Struct("<4s5H3L2H")
_LOCAL_HEADER_SIGNATURE = b"PK\x03\x04"
_CHUNK_BYTES = 1024 * 1024


def has_deflate64() -> bool:
    """Return whether the `inflate64` package is installed."""
    return importlib.util.find_spec("inflate64") is not None


class Deflate64Reader:
    """A binary stream of one Deflate64 member of an open zip file.

    `stream` is the seekable file the zip file was opened from. Raises
    `zipfile.BadZipFile` when the member's local header is damaged or the
    unpacked data does not match its CRC.
    """

    def __init__(self, stream: IO[bytes], info: zipfile.ZipInfo) -> None:
        import inflate64  # The optional `deflate64` extra.

        self._stream = stream
        self._info = info
        self._inflater = inflate64.Inflater()
        self._remaining = info.compress_size
        self._buffer = b""
        self._crc = 0
        self._finished = False
        self._position = info.header_offset + _local_header_size(stream, info)

    def read(self, size: int = -1) -> bytes:
        """Return up to `size` unpacked bytes, or all that remain for -1."""
        while not self._finished and (size < 0 or len(self._buffer) < size):
            self._fill()
        if size < 0:
            data = self._buffer
            self._buffer = b""
        else:
            data = self._buffer[:size]
            self._buffer = self._buffer[size:]
        return data

    def readable(self) -> bool:
        return True

    def close(self) -> None:
        """Release the buffers; the zip file itself stays open."""
        self._buffer = b""
        self._finished = True

    def __enter__(self) -> Deflate64Reader:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def _fill(self) -> None:
        if self._remaining <= 0:
            self._finish()
            return
        self._stream.seek(self._position)
        chunk = self._stream.read(min(_CHUNK_BYTES, self._remaining))
        if not chunk:
            raise zipfile.BadZipFile(f"{self._info.filename}: data ends early")
        self._position += len(chunk)
        self._remaining -= len(chunk)
        data = self._inflater.inflate(chunk)
        self._crc = zlib.crc32(data, self._crc)
        self._buffer += data

    def _finish(self) -> None:
        self._finished = True
        if self._crc != self._info.CRC:
            raise zipfile.BadZipFile(f"{self._info.filename}: bad CRC")


def _local_header_size(stream: IO[bytes], info: zipfile.ZipInfo) -> int:
    stream.seek(info.header_offset)
    header = stream.read(_LOCAL_HEADER.size)
    if len(header) != _LOCAL_HEADER.size:
        raise zipfile.BadZipFile(f"{info.filename}: truncated local header")
    fields = _LOCAL_HEADER.unpack(header)
    if fields[0] != _LOCAL_HEADER_SIGNATURE:
        raise zipfile.BadZipFile(f"{info.filename}: bad local header")
    name_length = fields[9]
    extra_length = fields[10]
    return _LOCAL_HEADER.size + name_length + extra_length
