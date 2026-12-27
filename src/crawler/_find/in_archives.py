"""Search for files inside zip, tar.gz, gz and 7z archives without unpacking them."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from crawler._archives.reader import DAMAGE_ERRORS
from crawler._archives.reader import list_archive_members
from crawler._common.progress import ProgressMeter
from crawler._exceptions import CrawlerError
from crawler._find.search import Criteria

__all__ = ["ArchivedFile", "search_archives"]

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ArchivedFile:
    """A file inside an archive, found by `Crawler.find_in_archives`.

    `size` is `None` in a `.gz` file, which does not record it.
    """

    archive: str
    name: str
    size: int | None
    modified: datetime


def search_archives(
    archives: Sequence[str],
    criteria: Criteria,
    failed: dict[str, str],
    *,
    show_progress: bool = False,
) -> list[ArchivedFile]:
    """Return the members of `archives` that match `criteria`.

    An archive that cannot be read is added to `failed` with the reason.
    """
    found: list[ArchivedFile] = []
    with ProgressMeter(
        "Searching archives", total=len(archives), enabled=show_progress
    ) as meter:
        for archive in meter.track(archives):
            try:
                found.extend(_search_archive(archive, criteria))
            except (CrawlerError, OSError, *DAMAGE_ERRORS) as exc:
                logger.warning("Could not read %s: %s", archive, exc)
                failed[archive] = str(exc)
    return found


def _search_archive(archive: str, criteria: Criteria) -> list[ArchivedFile]:
    found: list[ArchivedFile] = []
    for member in list_archive_members(archive):
        if not criteria.matches_path(member.name):
            continue
        if criteria.matches_stat(member.size, member.mtime):
            found.append(
                ArchivedFile(
                    archive=archive,
                    name=member.name,
                    size=member.size,
                    modified=datetime.fromtimestamp(member.mtime),
                )
            )
    return found
