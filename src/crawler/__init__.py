"""Find, sort, clean, compare and pack the files of a folder.

Everything starts with a `Crawler`::

    from crawler import Crawler

    crawler = Crawler("downloads")
    photos = crawler.find(category="images", min_size="1 MB")
    crawler.move(photos, "photos", if_exists="rename")

`compress` and `extract` work without one. Helpers for other programs are in
`crawler.archives`, `crawler.names`, `crawler.python` and `crawler.tools`.

On the command line, `crawler -h` lists the commands.
"""

from __future__ import annotations

import logging

from crawler._archive_search import ArchivedFile
from crawler._comparison import Comparison
from crawler._compression import compress
from crawler._compression import extract
from crawler._crawler import Crawler
from crawler._defaults import DEFAULT_IGNORE_DIRS
from crawler._duplicates import DuplicateGroup
from crawler._exceptions import BundleFormatError
from crawler._exceptions import CrawlerError
from crawler._exceptions import DamagedArchiveError
from crawler._exceptions import ExifToolError
from crawler._exceptions import ExtractionLimitError
from crawler._exceptions import IncompleteError
from crawler._exceptions import MissingPackageError
from crawler._exceptions import UnsafePathError
from crawler._exceptions import UnsupportedArchiveError
from crawler._file_info import FileInfo
from crawler._properties import read_properties
from crawler._summary import Summary
from crawler._version import __version__

# maildepot 1.1 imports these names from here. New code finds them in the module named.
from crawler.archives import DEFAULT_EXTRACTION_LIMITS as DEFAULT_EXTRACTION_LIMITS
from crawler.archives import ExtractionLimits as ExtractionLimits
from crawler.archives import is_archive_name as is_archive_name
from crawler.archives import iter_archive_members as iter_archive_members
from crawler.names import UniqueNames as UniqueNames
from crawler.names import safe_filename as safe_filename
from crawler.tools import HEAD_HASH_BYTES as HEAD_HASH_BYTES
from crawler.tools import ProgressMeter as ProgressMeter
from crawler.tools import atomic_path as atomic_path
from crawler.tools import human_size as human_size
from crawler.tools import iter_paths as iter_paths
from crawler.tools import normalize_path as normalize_path

# A library stays silent unless the application configures logging.
logging.getLogger(__name__).addHandler(logging.NullHandler())

__all__ = [
    "DEFAULT_IGNORE_DIRS",
    "ArchivedFile",
    "BundleFormatError",
    "Comparison",
    "Crawler",
    "CrawlerError",
    "DamagedArchiveError",
    "DuplicateGroup",
    "ExifToolError",
    "ExtractionLimitError",
    "FileInfo",
    "IncompleteError",
    "MissingPackageError",
    "Summary",
    "UnsafePathError",
    "UnsupportedArchiveError",
    "__version__",
    "compress",
    "extract",
    "read_properties",
]
