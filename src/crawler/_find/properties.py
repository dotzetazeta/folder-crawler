"""Read file properties, such as the author or the camera, with ExifTool.

ExifTool (https://exiftool.org) is a separate program that knows hundreds of file
formats. It is looked up in PATH each time, and one process reads many files, because
starting it takes longer than reading a file.
"""

from __future__ import annotations

import json
import logging
import re
import shutil
import subprocess
from collections.abc import Iterable
from collections.abc import Mapping
from collections.abc import Sequence
from datetime import datetime

from crawler._common.inputs import PathInput
from crawler._common.inputs import name_list
from crawler._common.inputs import path_list
from crawler._common.progress import ProgressMeter
from crawler._exceptions import ExifToolError

__all__ = [
    "PropertyValue",
    "find_property",
    "read_dates_taken",
    "read_properties",
    "read_property_table",
]

logger = logging.getLogger(__name__)

PropertyValue = str | int | float | bool | list[str | int | float | bool]

# One process per this many files keeps the progress meter moving.
_FILES_PER_PROCESS = 500
_PROPERTY_NAME = re.compile(r"[A-Za-z][\w:-]*")
# Properties that say when a photo or video was taken, the best one first.
_TAKEN_NAMES = ("DateTimeOriginal", "CreateDate", "MediaCreateDate")
_TAKEN = re.compile(r"(\d{4}):(\d\d):(\d\d) (\d\d):(\d\d):(\d\d)")
_HELP = (
    "ExifTool was not found in PATH. Install it from https://exiftool.org, on Windows "
    "with 'winget install OliverBetz.ExifTool', on macOS with 'brew install exiftool', "
    "on Debian or Ubuntu with 'apt install libimage-exiftool-perl'"
)


def read_properties(
    files: Iterable[PathInput],
    names: str | Iterable[str] = (),
    *,
    show_progress: bool = False,
) -> dict[str, dict[str, PropertyValue]]:
    """Return the properties of each file, as ExifTool reads them.

    `names` picks properties such as `["Author", "CreateDate"]`; without it, all are
    read. The result maps each path to its properties. A file that ExifTool cannot
    read has none. Raise `ExifToolError` when ExifTool is not in PATH.
    """
    paths = path_list(files)
    table = read_property_table(paths, name_list(names), show_progress=show_progress)
    return {path: table.get(path, {}) for path in paths}


def read_property_table(
    paths: Sequence[str], names: Sequence[str], *, show_progress: bool = False
) -> dict[str, dict[str, PropertyValue]]:
    """Return the properties `names` of `paths`; a file without any may be missing."""
    program = shutil.which("exiftool")
    if program is None:
        raise ExifToolError(_HELP)
    options: list[str] = []
    for name in names:
        # Spaces are allowed, as in "Create Date", the way ExifTool prints the names.
        tag = name.replace(" ", "")
        if not _PROPERTY_NAME.fullmatch(tag):
            raise ValueError(f"Not a property name: {name!r}")
        options.append(f"-{tag}")

    table: dict[str, dict[str, PropertyValue]] = {}
    with ProgressMeter(
        "Reading properties", total=len(paths), enabled=show_progress
    ) as meter:
        for start in range(0, len(paths), _FILES_PER_PROCESS):
            batch = paths[start : start + _FILES_PER_PROCESS]
            table.update(_run(program, options, batch))
            meter.advance(len(batch))
    return table


def find_property(
    properties: Mapping[str, PropertyValue], name: str
) -> PropertyValue | None:
    """Return the property `name`, written in any case and with or without spaces."""
    wanted = name.replace(" ", "").rpartition(":")[2].casefold()
    for known, value in properties.items():
        if known.casefold() == wanted:
            return value
    return None


def read_dates_taken(
    paths: Sequence[str], *, show_progress: bool = False
) -> dict[str, datetime]:
    """Return when each photo or video was taken, leaving out files without a date."""
    table = read_property_table(paths, _TAKEN_NAMES, show_progress=show_progress)
    dates: dict[str, datetime] = {}
    for path, properties in table.items():
        for name in _TAKEN_NAMES:
            taken = _parse_date(str(properties.get(name, "")))
            if taken is not None:
                dates[path] = taken
                break
    return dates


def _parse_date(text: str) -> datetime | None:
    match = _TAKEN.match(text)
    if match is None:
        return None
    try:
        return datetime(*(int(part) for part in match.groups()))  # type: ignore[arg-type]
    except ValueError:
        # Cameras without a set clock write 0000:00:00 00:00:00.
        return None


def _run(
    program: str, options: Sequence[str], paths: Sequence[str]
) -> dict[str, dict[str, PropertyValue]]:
    """Let one ExifTool process read `paths` and return the properties of each."""
    # Arguments go through standard input, one per line, because a command line
    # is too short for hundreds of paths.
    readable: list[str] = []
    for path in paths:
        if "\n" in path:
            logger.warning("Not reading properties, line break in name: %r", path)
            continue
        readable.append(path)
    if not readable:
        return {}
    command = [program, "-json", "-charset", "filename=utf8", "-api", "QuickTimeUTC"]
    completed = subprocess.run(
        [*command, "-@", "-"],
        input="\n".join([*options, *readable]).encode(),
        capture_output=True,
        check=False,
    )
    output = completed.stdout.decode("utf-8", errors="replace").strip()
    messages = completed.stderr.decode("utf-8", errors="replace").strip()
    # The status is 1 as soon as one file cannot be read. Others mean that ExifTool
    # itself does not work.
    if completed.returncode not in (0, 1):
        raise ExifToolError(f"ExifTool failed: {messages}")
    if messages:
        logger.debug("ExifTool: %s", messages)
    if not output:
        return {}
    try:
        records = json.loads(output)
    except ValueError as exc:
        raise ExifToolError(f"ExifTool gave no usable answer: {messages}") from exc
    return {record.pop("SourceFile"): record for record in records}
