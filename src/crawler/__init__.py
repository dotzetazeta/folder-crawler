"""Crawler: fast directory scanning and file manipulation for local disks.

Library use::

    from crawler import Crawler, FileFilter

    crawler = Crawler("~/Downloads")
    crawler.scan()
    images = crawler.find(FileFilter(category="images"))
    groups = crawler.find_duplicates()

Command line use::

    python -m crawler --root ~/Downloads stats
    crawler --root ~/Downloads find --category images
"""

from __future__ import annotations

import logging

from crawler._archives import DEFAULT_EXTRACTION_LIMITS
from crawler._archives import NO_EXTRACTION_LIMITS
from crawler._archives import ArchiveMember
from crawler._archives import ExtractionBudget
from crawler._archives import ExtractionLimits
from crawler._archives import LimitedReader
from crawler._archives import is_archive_name
from crawler._archives import iter_archive_members
from crawler._atomic import atomic_path
from crawler._bundle import iter_bundled_files
from crawler._bundle import join_files
from crawler._bundle import split_bundle
from crawler._categories import CATEGORIES
from crawler._categories import FILE_CATEGORIES
from crawler._categories import categorize
from crawler._cleaning import CacheItems
from crawler._cleaning import find_cache_items
from crawler._compression import ArchiveFormat
from crawler._compression import archive_format
from crawler._compression import compress
from crawler._compression import compress_gz
from crawler._compression import compress_tar_gz
from crawler._compression import compress_zip
from crawler._compression import decompress_gz
from crawler._compression import extract
from crawler._compression import extract_tar_gz
from crawler._compression import extract_zip
from crawler._core import DEFAULT_BUNDLE_EXTRA_FILES
from crawler._core import Crawler
from crawler._defaults import DEFAULT_CACHE_DIR_PATTERNS
from crawler._defaults import DEFAULT_CACHE_FILE_PATTERNS
from crawler._defaults import DEFAULT_IGNORE_DIRS
from crawler._defaults import ENVIRONMENT_MARKERS
from crawler._defaults import PROTECTED_DIR_NAMES
from crawler._duplicates import HEAD_HASH_BYTES
from crawler._duplicates import DuplicateBy
from crawler._duplicates import DuplicateGroup
from crawler._duplicates import KeepWhich
from crawler._duplicates import find_duplicate_groups
from crawler._duplicates import hash_file
from crawler._exceptions import BundleFormatError
from crawler._exceptions import CrawlerError
from crawler._exceptions import ExtractionLimitError
from crawler._exceptions import UnsafePathError
from crawler._exceptions import UnsupportedArchiveError
from crawler._filenames import WINDOWS_RESERVED_NAMES
from crawler._filenames import UniqueNames
from crawler._filenames import safe_filename
from crawler._filenames import slugify
from crawler._filenames import split_extension
from crawler._filtering import FileFilter
from crawler._formatting import human_size
from crawler._naming import NameCase
from crawler._naming import camel_to_snake
from crawler._naming import convert_case
from crawler._naming import snake_to_camel
from crawler._progress import ProgressMeter
from crawler._protection import ProtectedPaths
from crawler._protection import is_environment_dir
from crawler._python_source import StripOptions
from crawler._python_source import strip_source
from crawler._scanning import ScanOptions
from crawler._scanning import iter_paths
from crawler._scanning import normalize_path
from crawler._sorting import SortBy
from crawler._sorting import SortOrder
from crawler._sorting import sort_paths
from crawler._summary import Summary
from crawler._summary import Tally
from crawler._tree import TreeRenderer
from crawler._version import __version__

# A library stays silent unless the application configures logging.
logging.getLogger(__name__).addHandler(logging.NullHandler())

__all__ = [
    "CATEGORIES",
    "DEFAULT_BUNDLE_EXTRA_FILES",
    "DEFAULT_CACHE_DIR_PATTERNS",
    "DEFAULT_CACHE_FILE_PATTERNS",
    "DEFAULT_EXTRACTION_LIMITS",
    "DEFAULT_IGNORE_DIRS",
    "ENVIRONMENT_MARKERS",
    "FILE_CATEGORIES",
    "HEAD_HASH_BYTES",
    "NO_EXTRACTION_LIMITS",
    "PROTECTED_DIR_NAMES",
    "WINDOWS_RESERVED_NAMES",
    "ArchiveFormat",
    "ArchiveMember",
    "BundleFormatError",
    "CacheItems",
    "Crawler",
    "CrawlerError",
    "DuplicateBy",
    "DuplicateGroup",
    "ExtractionBudget",
    "ExtractionLimitError",
    "ExtractionLimits",
    "FileFilter",
    "KeepWhich",
    "LimitedReader",
    "NameCase",
    "ProgressMeter",
    "ProtectedPaths",
    "ScanOptions",
    "SortBy",
    "SortOrder",
    "StripOptions",
    "Summary",
    "Tally",
    "TreeRenderer",
    "UniqueNames",
    "UnsafePathError",
    "UnsupportedArchiveError",
    "__version__",
    "archive_format",
    "atomic_path",
    "camel_to_snake",
    "categorize",
    "compress",
    "compress_gz",
    "compress_tar_gz",
    "compress_zip",
    "convert_case",
    "decompress_gz",
    "extract",
    "extract_tar_gz",
    "extract_zip",
    "find_cache_items",
    "find_duplicate_groups",
    "hash_file",
    "human_size",
    "is_archive_name",
    "is_environment_dir",
    "iter_archive_members",
    "iter_bundled_files",
    "iter_paths",
    "join_files",
    "normalize_path",
    "safe_filename",
    "slugify",
    "snake_to_camel",
    "sort_paths",
    "split_bundle",
    "split_extension",
    "strip_source",
]
