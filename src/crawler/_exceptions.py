"""Exceptions raised by the crawler package."""

from __future__ import annotations

from typing import Any

__all__ = [
    "BundleFormatError",
    "CrawlerError",
    "DamagedArchiveError",
    "ExifToolError",
    "ExtractionLimitError",
    "IncompleteError",
    "MissingPackageError",
    "UnsafePathError",
    "UnsupportedArchiveError",
]


class CrawlerError(Exception):
    """Base class for every error raised by the crawler package."""


class BundleFormatError(CrawlerError, ValueError):
    """A bundle file has missing or mismatched file markers."""


class DamagedArchiveError(CrawlerError, ValueError):
    """An archive is damaged, incomplete or not of the kind its name says."""


class ExifToolError(CrawlerError):
    """ExifTool, which reads file properties, is missing or did not work."""


class MissingPackageError(CrawlerError, ImportError):
    """A feature needs an optional package that is not installed."""


class IncompleteError(CrawlerError):
    """Some files could not be processed. The others were.

    `done` is what the call would have returned without the failures, such as the
    dict of old and new paths of `Crawler.move`. `failed` maps each path that was not
    processed to the reason.
    """

    # The type of `done` is the return type of the call that raised the error.
    def __init__(self, action: str, done: Any, failed: dict[str, str]) -> None:
        self.action = action
        self.done = done
        self.failed = failed
        path, reason = next(iter(failed.items()))
        text = f"{len(failed)} path(s) not {action}: {path} ({reason})"
        if len(failed) > 1:
            text = f"{text} and {len(failed) - 1} more, see .failed"
        super().__init__(text)


class ExtractionLimitError(CrawlerError, ValueError):
    """An archive produced more bytes or members than its extraction limits allow."""


class UnsafePathError(CrawlerError, ValueError):
    """An archive or bundle member would be written outside its destination."""


class UnsupportedArchiveError(CrawlerError, ValueError):
    """The archive format cannot be determined from the file name."""
