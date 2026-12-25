"""Size, date, category and properties of files."""

from __future__ import annotations

import os
from collections.abc import Sequence
from dataclasses import dataclass
from dataclasses import field
from datetime import datetime

from crawler._common.categories import categorize
from crawler._common.progress import ProgressMeter
from crawler._find.properties import PropertyValue
from crawler._find.properties import read_property_table

__all__ = ["FileInfo", "read_file_info"]


@dataclass(frozen=True)
class FileInfo:
    """What `Crawler.file_info` tells about one file.

    `size` is in bytes, `modified` in local time. `properties` holds the properties that
    were asked for and that the file has.
    """

    path: str
    size: int
    modified: datetime
    category: str
    properties: dict[str, PropertyValue] = field(default_factory=dict)


def read_file_info(
    paths: Sequence[str], properties: Sequence[str] = (), *, show_progress: bool = False
) -> list[FileInfo]:
    """Return the details of each file, raising `OSError` for a missing one."""
    table: dict[str, dict[str, PropertyValue]] = {}
    if properties:
        table = read_property_table(paths, properties, show_progress=show_progress)
    details: list[FileInfo] = []
    with ProgressMeter(
        "Reading sizes", total=len(paths), enabled=show_progress
    ) as meter:
        for path in meter.track(paths):
            file_stat = os.stat(path)
            details.append(
                FileInfo(
                    path=path,
                    size=file_stat.st_size,
                    modified=datetime.fromtimestamp(file_stat.st_mtime),
                    category=categorize(path),
                    properties=table.get(path, {}),
                )
            )
    return details
