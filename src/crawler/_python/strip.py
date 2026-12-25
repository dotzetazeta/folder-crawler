"""Strip comments and docstrings from files on disk."""

from __future__ import annotations

import logging
import shutil
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from crawler._common.atomic import atomic_path
from crawler._common.atomic import write_text_atomic
from crawler._common.names import UniqueNames
from crawler._common.progress import ProgressMeter
from crawler._python.source import strip_source

__all__ = ["StripSettings", "strip_files"]

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class StripSettings:
    """The keywords of `Crawler.strip`, handed on as one value."""

    comments: bool
    docstrings: bool
    sort_imports: bool
    format: bool
    backup_suffix: str | None
    dry_run: bool


def strip_files(
    paths: Sequence[str],
    settings: StripSettings,
    failed: dict[str, str],
    *,
    show_progress: bool = False,
) -> list[str]:
    """Strip the Python files `paths` in place and return those that changed.

    A file that is not valid Python is added to `failed` with the reason.
    """
    changed: list[str] = []
    with ProgressMeter("Stripping", total=len(paths), enabled=show_progress) as meter:
        for path in meter.track(paths):
            try:
                if _strip_file(Path(path), settings):
                    changed.append(path)
            except (OSError, UnicodeDecodeError, SyntaxError) as exc:
                logger.warning("Could not strip %s: %s", path, exc)
                failed[path] = str(exc)
    return changed


def _strip_file(path: Path, settings: StripSettings) -> bool:
    """Strip one Python file, returning whether it changed."""
    original = path.read_text(encoding="utf-8")
    stripped = strip_source(
        original,
        comments=settings.comments,
        docstrings=settings.docstrings,
        sort_imports=settings.sort_imports,
        format=settings.format,
    )
    if stripped == original:
        return False
    logger.info("%s %s", "Would strip" if settings.dry_run else "Stripping", path)
    if settings.dry_run:
        return True
    if settings.backup_suffix:
        _back_up(path, settings.backup_suffix)
    line_ending = "\r\n" if b"\r\n" in path.read_bytes() else "\n"
    write_text_atomic(path, stripped, line_ending=line_ending)
    return True


def _back_up(path: Path, suffix: str) -> None:
    """Copy `path` to a free name, because an older backup may be the only original."""
    names = UniqueNames(path.parent.as_posix())
    backup_path = path.with_name(names.reserve(f"{path.name}{suffix}"))
    with atomic_path(backup_path) as temporary:
        shutil.copy2(path, temporary)
