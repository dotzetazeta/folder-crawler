"""Open the members of zip files, also those that Python cannot unpack itself."""

from __future__ import annotations

import time
import zipfile
from typing import IO

from crawler._archives.deflate64 import ZIP_DEFLATE64
from crawler._archives.deflate64 import Deflate64Reader
from crawler._archives.deflate64 import has_deflate64

__all__ = ["member_time", "open_zip_member", "unreadable_reason"]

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


def unreadable_reason(info: zipfile.ZipInfo) -> str | None:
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


def member_time(info: zipfile.ZipInfo) -> float:
    """Return the modification time of a member in seconds, or 0 without a valid one."""
    try:
        return time.mktime((*info.date_time, 0, 0, -1))
    except (OverflowError, ValueError):
        return 0.0
