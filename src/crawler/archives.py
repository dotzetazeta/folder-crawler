"""Read archive members as streams, within limits that stop zip bombs.

`iter_archive_members` walks the files of a zip, tar.gz, gz or 7z archive without
writing anything to disk, so callers can hash, filter or copy members one at a time.
Reading `.7z` files needs the optional package py7zr, the extra `7z`.
`ExtractionLimits` bounds what any archive may produce. The limits are checked against
the bytes actually read, never against the sizes an archive header claims, so a forged
header cannot get past them.
"""

from __future__ import annotations

from crawler._archives.limits import DEFAULT_EXTRACTION_LIMITS
from crawler._archives.limits import NO_EXTRACTION_LIMITS
from crawler._archives.limits import BinaryReader
from crawler._archives.limits import ExtractionBudget
from crawler._archives.limits import ExtractionLimits
from crawler._archives.limits import LimitedReader
from crawler._archives.member import ArchiveMember
from crawler._archives.reader import ArchiveFormat
from crawler._archives.reader import archive_format
from crawler._archives.reader import is_archive_name
from crawler._archives.reader import iter_archive_members

__all__ = [
    "DEFAULT_EXTRACTION_LIMITS",
    "NO_EXTRACTION_LIMITS",
    "ArchiveFormat",
    "ArchiveMember",
    "BinaryReader",
    "ExtractionBudget",
    "ExtractionLimits",
    "LimitedReader",
    "archive_format",
    "is_archive_name",
    "iter_archive_members",
]
