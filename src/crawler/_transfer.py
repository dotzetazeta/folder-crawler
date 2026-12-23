"""Move, copy, rename and delete files so that no file is lost on the way.

Every action works on a list and goes on after a file that fails. Two files of one call
never get the same place, and an existing file is only replaced on request.
"""

from __future__ import annotations

import logging
import os
import posixpath
import shutil
from collections.abc import Sequence
from dataclasses import dataclass
from dataclasses import field
from pathlib import Path
from typing import Literal
from typing import get_args

from send2trash import send2trash

from crawler._atomic import atomic_path
from crawler._cleaning import delete_path
from crawler._inputs import check_choice
from crawler._progress import ProgressMeter
from crawler.names import UniqueNames

__all__ = [
    "Action",
    "IfExists",
    "Outcome",
    "Transfer",
    "is_real_directory",
    "remove_paths",
]

logger = logging.getLogger(__name__)

Action = Literal["move", "copy", "rename"]
IfExists = Literal["error", "skip", "overwrite", "rename"]

_TITLES: dict[str, str] = {"move": "Moving", "copy": "Copying", "rename": "Renaming"}


@dataclass
class Outcome:
    """What a change did so far; it stays correct when the change is interrupted."""

    done: dict[str, str] = field(default_factory=dict)
    failed: dict[str, str] = field(default_factory=dict)
    directories: set[str] = field(default_factory=set)


class Transfer:
    """One call of move, copy or rename, for all of its files.

    `if_exists` says what happens to a file whose place is taken: `"error"` refuses the
    whole call before anything is changed, `"skip"` leaves the file where it is,
    `"overwrite"` replaces the existing one and `"rename"` numbers the new name.
    A dry run goes through the same checks and changes nothing.

    With `is_undo`, the targets are places that the files had before. A file whose place
    is taken fails alone, and names that differ only in case are different places, as
    they were then.
    """

    def __init__(
        self,
        action: Action,
        *,
        if_exists: IfExists = "error",
        dry_run: bool = False,
        show_progress: bool = False,
        is_undo: bool = False,
    ) -> None:
        check_choice("if_exists", if_exists, get_args(IfExists))
        self.action = action
        self.if_exists = if_exists
        self.dry_run = dry_run
        self.show_progress = show_progress
        self.is_undo = is_undo
        self._names: dict[str, UniqueNames] = {}
        # Places that files of this call took, and places they left.
        self._taken: set[str] = set()
        self._left: set[str] = set()

    def run(self, pairs: Sequence[tuple[str, str]], outcome: Outcome) -> None:
        """Bring each `(source, target)` pair to its place and record it in `outcome`.

        Raise `FileExistsError` before any change when a place is taken and
        `if_exists` is `"error"`.
        """
        ordered = pairs
        if self.action != "copy":
            ordered = _free_places_first(pairs)
        if self.if_exists == "error" and not self.is_undo:
            self._refuse_clashes(ordered)
        title = _TITLES[self.action]
        with ProgressMeter(
            title, total=len(ordered), enabled=self.show_progress
        ) as meter:
            for source, target in meter.track(ordered):
                self._process(source, target, outcome)

    def _refuse_clashes(self, pairs: Sequence[tuple[str, str]]) -> None:
        """Raise `FileExistsError` when any target is taken, or wanted twice."""
        clashes: list[str] = []
        for source, target in pairs:
            if not os.path.lexists(source) or self._stays(source, target):
                continue
            if self._is_taken(source, target):
                clashes.append(target)
            self._taken.add(self._place(target))
            self._left.add(source)
        self._taken.clear()
        self._left.clear()
        if clashes:
            raise FileExistsError(
                f"Nothing changed, {len(clashes)} of {len(pairs)} new names are taken, "
                f"such as {clashes[0]}; choose if_exists 'skip', "
                "'overwrite' or 'rename'"
            )

    def _process(self, source: str, target: str, outcome: Outcome) -> None:
        if not os.path.lexists(source):
            self._fail(source, "missing", outcome)
            return
        if self._stays(source, target):
            outcome.done[source] = target
            return
        if self.if_exists == "skip" and self._is_taken(source, target):
            logger.info("Skipping %s, %s exists", source, target)
            return
        if self.if_exists == "rename" and self._needs_number(source, target):
            target = self._numbered(target)
        reason = self._refusal(source, target)
        if reason is not None:
            self._fail(source, reason, outcome)
            return
        self._carry_out(source, target, outcome)

    def _carry_out(self, source: str, target: str, outcome: Outcome) -> None:
        verb = f"Would {self.action}" if self.dry_run else _TITLES[self.action]
        logger.info("%s %s -> %s", verb, source, target)
        is_directory = is_real_directory(source)
        if not self.dry_run:
            try:
                Path(target).parent.mkdir(parents=True, exist_ok=True)
                if self.action == "copy":
                    _copy(source, target)
                else:
                    _move(source, target)
            except OSError as exc:
                self._fail(source, str(exc), outcome)
                return
        if is_directory:
            outcome.directories.add(source)
        self._taken.add(self._place(target))
        self._left.add(source)
        outcome.done[source] = target

    def _refusal(self, source: str, target: str) -> str | None:
        """Return why `source` must not go to `target`, or `None` when it can."""
        if self._place(target) in self._taken:
            # Replacing it would lose a file of this very call.
            return f"another file already went to {target}"
        if is_real_directory(source) and Path(target).is_relative_to(source):
            return f"{target} is inside it"
        if not self._is_taken(source, target):
            return None
        if self.if_exists != "overwrite":
            return f"{target} exists"
        if is_real_directory(target) or is_real_directory(source):
            return f"{target} exists, and folders are not replaced"
        return None

    def _is_taken(self, source: str, target: str) -> bool:
        """Return whether another file is at `target`, also one of a dry run."""
        if self._place(target) in self._taken:
            return True
        if not os.path.lexists(target):
            return False
        if self.action == "copy":
            return True
        return target not in self._left and not _is_same_place(source, target)

    def _place(self, path: str) -> str:
        """Return the same text for all names that one place has on Windows."""
        return path if self.is_undo else path.casefold()

    def _stays(self, source: str, target: str) -> bool:
        return self.action != "copy" and source == target

    def _needs_number(self, source: str, target: str) -> bool:
        if posixpath.dirname(source) != posixpath.dirname(target):
            # `UniqueNames` also sees `Mail.pst` beside `mail.pst`, which are two files
            # here and one file on Windows.
            return True
        return self._is_taken(source, target)

    def _numbered(self, target: str) -> str:
        """Return `target`, with a number when its name is taken."""
        directory, name = posixpath.split(target)
        if directory not in self._names:
            self._names[directory] = UniqueNames(directory)
        while True:
            candidate = posixpath.join(directory, self._names[directory].reserve(name))
            if self._place(candidate) not in self._taken:
                return candidate

    def _fail(self, source: str, reason: str, outcome: Outcome) -> None:
        logger.warning("Could not %s %s: %s", self.action, source, reason)
        outcome.failed[source] = reason


def remove_paths(
    paths: Sequence[str],
    outcome: Outcome,
    *,
    to_trash: bool = False,
    dry_run: bool = False,
    show_progress: bool = False,
) -> None:
    """Delete files and directory trees, or move them to the recycle bin."""
    verb = "Moving to the recycle bin" if to_trash else "Removing"
    if dry_run:
        verb = "Would remove"
    with ProgressMeter("Removing", total=len(paths), enabled=show_progress) as meter:
        for path in meter.track(paths):
            if _is_below(path, outcome.directories):
                # It went with its directory.
                outcome.done[path] = path
                continue
            if not os.path.lexists(path):
                logger.warning("Could not remove %s: missing", path)
                outcome.failed[path] = "missing"
                continue
            is_directory = is_real_directory(path)
            logger.info("%s %s", verb, path)
            try:
                if not dry_run:
                    _delete(path, to_trash=to_trash)
            except OSError as exc:
                logger.warning("Could not remove %s: %s", path, exc)
                outcome.failed[path] = str(exc)
                continue
            outcome.done[path] = path
            if is_directory:
                outcome.directories.add(path)


def is_real_directory(path: str) -> bool:
    """Return whether `path` is a directory and not a link to one."""
    return os.path.isdir(path) and not os.path.islink(path)


def _free_places_first(pairs: Sequence[tuple[str, str]]) -> list[tuple[str, str]]:
    """Order the pairs so that a file leaves its place before another one takes it.

    Renaming `2.txt` to `1.txt` and `3.txt` to `2.txt` works only in that order. Files
    that swap their names keep the given order, and the first one finds its place taken.
    """
    waiting = dict(pairs)
    ordered: list[tuple[str, str]] = []
    for first in dict(pairs):
        chain: list[str] = []
        source = first
        while source in waiting and source not in chain:
            chain.append(source)
            source = waiting[source]
        for path in reversed(chain):
            ordered.append((path, waiting.pop(path)))
    return ordered


def _is_same_place(source: str, target: str) -> bool:
    """Return whether only the case differs, on a system that ignores case."""
    if source.casefold() != target.casefold():
        return False
    try:
        return Path(source).samefile(target)
    except OSError:
        return False


def _is_below(path: str, directories: set[str]) -> bool:
    for parent in Path(path).parents:
        if parent.as_posix() in directories:
            return True
    return False


def _copy(source: str, target: str) -> None:
    if is_real_directory(source):
        with atomic_path(Path(target)) as temporary:
            shutil.copytree(source, temporary, symlinks=True)
        return
    with atomic_path(Path(target)) as temporary:
        shutil.copy2(source, temporary)


def _move(source: str, target: str) -> None:
    try:
        os.replace(source, target)
        return
    except OSError:
        if not _is_other_disk(source, target):
            raise
    # Another disk needs a copy. The original goes only once the copy is complete.
    if os.path.islink(source):
        with atomic_path(Path(target)) as temporary:
            temporary.symlink_to(os.readlink(source))
    else:
        _copy(source, target)
    delete_path(source)


def _is_other_disk(source: str, target: str) -> bool:
    return os.lstat(source).st_dev != os.stat(posixpath.dirname(target)).st_dev


def _delete(path: str, *, to_trash: bool) -> None:
    if to_trash:
        # The recycle bin of Windows wants backslashes.
        send2trash(os.path.normpath(path))
        return
    delete_path(path)
