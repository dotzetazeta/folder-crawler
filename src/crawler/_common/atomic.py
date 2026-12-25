"""Write files so that an interrupted write never leaves a half-written target."""

from __future__ import annotations

import os
import shutil
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

__all__ = ["atomic_path", "write_text_atomic"]


@contextmanager
def atomic_path(target: Path) -> Iterator[Path]:
    """Yield a temporary path next to `target` and move it into place on success.

    If the block raises, including on `KeyboardInterrupt`, the temporary file or
    directory is deleted and `target` is left untouched.
    """
    temporary = target.with_name(f".{target.name}.{os.getpid()}.part")
    try:
        yield temporary
        temporary.replace(target)
    finally:
        if temporary.is_dir() and not temporary.is_symlink():
            shutil.rmtree(temporary)
        else:
            temporary.unlink(missing_ok=True)


def write_text_atomic(
    target: Path, text: str, *, encoding: str = "utf-8", line_ending: str = "\n"
) -> None:
    """Write `text` to `target` atomically, with the same line ending everywhere."""
    with atomic_path(target) as temporary:
        temporary.write_text(text, encoding=encoding, newline=line_ending)
