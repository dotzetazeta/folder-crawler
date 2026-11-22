"""Exceptions raised by the crawler package."""

from __future__ import annotations

__all__ = [
    "BundleFormatError",
    "CrawlerError",
    "ExtractionLimitError",
    "UnsafePathError",
    "UnsupportedArchiveError",
]


class CrawlerError(Exception):
    """Base class for every error raised by the crawler package."""


class BundleFormatError(CrawlerError, ValueError):
    """A bundle file has missing or mismatched file markers."""


class ExtractionLimitError(CrawlerError, ValueError):
    """An archive produced more bytes or members than its extraction limits allow."""


class UnsafePathError(CrawlerError, ValueError):
    """An archive or bundle member would be written outside its destination."""


class UnsupportedArchiveError(CrawlerError, ValueError):
    """The archive format cannot be determined from the file name."""
