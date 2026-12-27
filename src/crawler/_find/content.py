"""Search for text inside files, without loading a whole file into memory."""

from __future__ import annotations

import codecs
import logging

__all__ = ["file_contains"]

logger = logging.getLogger(__name__)

_CHUNK_CHARACTERS = 1024 * 1024
_HEAD_BYTES = 8192
# Windows programs write UTF-16 with one of these marks at the start of the file.
_ENCODING_MARKS = (
    (codecs.BOM_UTF8, "utf-8-sig"),
    (codecs.BOM_UTF16_LE, "utf-16"),
    (codecs.BOM_UTF16_BE, "utf-16"),
)


def file_contains(path: str, text: str) -> bool:
    """Return whether the text file `path` contains `text`, in any case.

    Files are read as UTF-8, or as UTF-16 when they start with its mark. Binary files
    contain no text, and unreadable files are logged.
    """
    wanted = text.casefold()
    try:
        encoding = _text_encoding(path)
        if encoding is None:
            return False
        kept = ""
        with open(path, encoding=encoding, errors="replace") as handle:
            while chunk := handle.read(_CHUNK_CHARACTERS):
                window = kept + chunk.casefold()
                if wanted in window:
                    return True
                # The text may begin in this chunk and end in the next one.
                kept = window[max(0, len(window) - len(wanted) + 1) :]
    except (OSError, UnicodeError) as exc:
        logger.warning("Could not read %s (%s)", path, exc)
    return False


def _text_encoding(path: str) -> str | None:
    """Return the encoding of a text file, or `None` for a binary file."""
    with open(path, "rb") as handle:
        head = handle.read(_HEAD_BYTES)
    for mark, encoding in _ENCODING_MARKS:
        if head.startswith(mark):
            return encoding
    return None if b"\x00" in head else "utf-8"
