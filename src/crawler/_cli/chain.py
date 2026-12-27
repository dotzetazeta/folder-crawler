"""Chained command line steps, where the paths of one step feed the next.

Steps come from shell pipes (`crawler find ... | crawler remove`) or from chain
options in one command (`crawler find ... --compress a.zip --move-to archive`).
"""

from __future__ import annotations

import argparse
import logging
import os
import posixpath
import re
import stat
import sys
from collections.abc import Callable
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TextIO
from typing import TypeVar
from typing import get_args

from crawler._cli.journal import record_change
from crawler._cli.options import add_dry_run
from crawler._cli.options import add_if_exists
from crawler._cli.options import make_crawler
from crawler._cli.options import wrap
from crawler._common.names import NameCase
from crawler._common.paths import normalize_path
from crawler._exceptions import IncompleteError
from crawler._find.search import compile_regex

__all__ = [
    "Chain",
    "Step",
    "add_chain_options",
    "read_input_paths",
    "required_input",
]

logger = logging.getLogger(__name__)

ResultType = TypeVar("ResultType")

_CHAIN_HELP = (
    "These options run after the command, in the order given, each on the paths "
    "the step before produced. --compress hands on the archive."
)


@dataclass(frozen=True)
class Step:
    """One step of a chain: its name, such as `"move"`, and its arguments."""

    name: str
    values: tuple[str, ...] = ()


class AppendStep(argparse.Action):
    """Record a chain option as a `Step`, keeping the order of the command line."""

    def __call__(
        self,
        parser: argparse.ArgumentParser,
        namespace: argparse.Namespace,
        values: str | Sequence[str] | None,
        option_string: str | None = None,
    ) -> None:
        """Add the step to those collected so far."""
        if values is None:
            arguments: tuple[str, ...] = ()
        elif isinstance(values, str):
            arguments = (values,)
        else:
            arguments = tuple(values)
        steps = list(getattr(namespace, self.dest, None) or ())
        steps.append(Step(self.const, arguments))
        setattr(namespace, self.dest, steps)


class Chain:
    """Run steps in order, each on the paths the previous one produced.

    A file that fails is added to `failures` and the others go on to the next step.
    """

    def __init__(self, args: argparse.Namespace) -> None:
        self.failures: dict[str, str] = {}
        self._args = args
        self._crawler = make_crawler(args)
        self._changes: list[dict[str, str]] = []

    def run(self, paths: Sequence[str], steps: Sequence[Step]) -> list[str]:
        """Return the paths that the last step produced.

        Raise `ValueError` when `remove` is not the last step, or would delete the
        archive made just before.
        """
        _check_order(steps)
        result = list(paths)
        try:
            for step in steps:
                if result:
                    result = self._run_step(step, result)
        finally:
            record_change(self._changes)
        return result

    def _run_step(self, step: Step, paths: list[str]) -> list[str]:
        if step.name == "remove":
            return self._remove(paths)
        if step.name == "compress":
            return [self._compress(paths, step.values[0])]
        self._crawler.last_change = {}
        try:
            renamed = self._attempt(lambda: self._transfer(step, paths))
        finally:
            # Also after Ctrl+C, when some of the files were moved.
            self._changes.append(self._crawler.last_change)
        if step.name in ("move", "copy"):
            return list(renamed.values())
        return self._apply_renames(paths, renamed)

    def _transfer(self, step: Step, paths: list[str]) -> dict[str, str]:
        crawler, value = self._crawler, step.values[0]
        if_exists, dry_run = self._args.if_exists, self._args.dry_run
        if step.name in ("move", "copy"):
            action = crawler.move if step.name == "move" else crawler.copy
            return action(
                paths,
                value,
                subfolder=self._args.subfolder,
                if_exists=if_exists,
                dry_run=dry_run,
            )
        name: str | Callable[[str], str] = value
        if step.name == "replace":
            name = _replacer(value, step.values[1], is_regex=self._args.replace_regex)
        if step.name == "rename-case":
            # The parser only lets the known cases through.
            case: NameCase = value  # type: ignore[assignment]
            return crawler.rename_case(
                paths, case, if_exists=if_exists, dry_run=dry_run
            )
        return crawler.rename(paths, name, if_exists=if_exists, dry_run=dry_run)

    def _remove(self, paths: list[str]) -> list[str]:
        to_trash, dry_run = self._args.to_trash, self._args.dry_run
        return self._attempt(
            lambda: self._crawler.remove(paths, to_trash=to_trash, dry_run=dry_run)
        )

    def _compress(self, paths: list[str], archive: str) -> str:
        """Pack the paths with names relative to --root, or to what they share."""
        crawler = self._crawler
        roots = [f"{root.rstrip('/')}/" for root in crawler.roots]
        for path in map(normalize_path, paths):
            if not self._args.root or not f"{path}/".startswith(tuple(roots)):
                crawler = make_crawler(self._args, _common_parent(paths))
                break
        return self._attempt(
            lambda: crawler.compress(
                paths,
                archive,
                if_exists=self._args.if_exists,
                remove_originals=self._args.remove_originals,
                dry_run=self._args.dry_run,
            )
        )

    def _attempt(self, call: Callable[[], ResultType]) -> ResultType:
        """Return what `call` did, and collect what it could not do."""
        try:
            return call()
        except IncompleteError as exc:
            self.failures.update(exc.failed)
            done: ResultType = exc.done
            return done

    def _apply_renames(self, paths: list[str], renamed: dict[str, str]) -> list[str]:
        """Return the paths after a rename, without those that failed."""
        result: list[str] = []
        for path in map(normalize_path, paths):
            if path not in self.failures:
                result.append(renamed.get(path, path))
        return result


def read_input_paths(
    arguments: Sequence[str], stream: TextIO | None = None
) -> list[str] | None:
    """Return the paths given as arguments, or else the lines piped into stdin.

    Return `None` when there are no arguments and stdin is a terminal, so the
    caller can apply its own default.
    """
    if arguments:
        return list(arguments)
    source = stream if stream is not None else sys.stdin
    if source is None or source.isatty():
        return None
    if _is_null_device(source):
        return None

    paths: list[str] = []
    for line in source:
        path = line.rstrip("\r\n")
        if not path.strip():
            continue
        # Some shells add a space (`echo a.txt | ...`), but a name may have one too.
        if not os.path.lexists(path):
            path = path.strip()
        paths.append(path)
    return paths


def required_input(arguments: Sequence[str]) -> list[str]:
    """Return the paths from the arguments or the pipe, raising without any source."""
    paths = read_input_paths(arguments)
    if paths is None:
        raise ValueError("Give paths as arguments or pipe them in, one per line")
    return paths


def add_chain_options(command: argparse.ArgumentParser) -> None:
    """Add the options that run further steps, and those that steer them."""
    add_if_exists(command)
    add_dry_run(command)
    group = command.add_argument_group("chain steps", wrap(_CHAIN_HELP))
    _add_step(group, "--move-to", "move", "DIR", "move the paths into DIR")
    _add_step(
        group,
        "--copy-to",
        "copy",
        "DIR",
        "copy the paths into DIR; the next step gets the copies",
    )
    _add_step(
        group,
        "--rename-to",
        "rename",
        "PATTERN",
        "rename the files, such as 'scan-{number:03}{extension}'",
    )
    _add_step(
        group,
        "--replace",
        "replace",
        ("OLD", "NEW"),
        "replace OLD with NEW in the file names",
    )
    group.add_argument(
        "--rename-case",
        dest="steps",
        action=AppendStep,
        const="rename-case",
        choices=get_args(NameCase),
        help="rename the files to this naming style",
    )
    _add_step(
        group,
        "--compress",
        "compress",
        "ARCHIVE",
        "put the paths into ARCHIVE (.zip, .tar.gz, .tgz or .gz)",
    )
    _add_step(
        group, "--remove", "remove", (), "delete the paths; must be the last step"
    )
    _add_step_settings(command)
    command.set_defaults(steps=())


def _add_step(
    group: argparse._ArgumentGroup,
    option: str,
    step: str,
    metavar: str | tuple[str, ...],
    help_text: str,
) -> None:
    count = None if isinstance(metavar, str) else len(metavar)
    group.add_argument(
        option,
        dest="steps",
        action=AppendStep,
        const=step,
        nargs=count,
        metavar=metavar or None,
        help=help_text,
    )


def _add_step_settings(command: argparse.ArgumentParser) -> None:
    group = command.add_argument_group("settings for the steps")
    group.add_argument(
        "--subfolder",
        default="",
        metavar="PATTERN",
        help=(
            "when moving or copying, sort into subfolders: {category}, {folder}, "
            "{extension}, {modified:%%Y/%%m} or {taken:%%Y}, which needs ExifTool"
        ),
    )
    group.add_argument(
        "--replace-regex",
        action="store_true",
        help="read OLD of --replace as a regular expression",
    )
    group.add_argument(
        "--remove-originals",
        action="store_true",
        help="delete the packed files after checking the archive",
    )
    group.add_argument(
        "--to-trash",
        action="store_true",
        help="with --remove, use the recycle bin instead of deleting for good",
    )


def _is_null_device(stream: TextIO) -> bool:
    """Return whether nothing is connected to `stream`, as in a scheduled task."""
    try:
        mode = os.fstat(stream.fileno()).st_mode
    except (OSError, ValueError):
        return False
    return stat.S_ISCHR(mode)


def _check_order(steps: Sequence[Step]) -> None:
    names = [step.name for step in steps]
    if "remove" in names[:-1]:
        raise ValueError("remove must be the last step of a chain")
    if "compress" in names and "remove" in names:
        raise ValueError(
            "--remove would delete the new archive, not the files in it; "
            "--remove-originals deletes the files after checking the archive"
        )


def _replacer(old: str, new: str, *, is_regex: bool) -> Callable[[str], str]:
    """Return a function that replaces `old` with `new` in a file name."""
    if not old:
        raise ValueError("The text to replace is empty")
    if not is_regex:
        return lambda name: name.replace(old, new)
    pattern = compile_regex(old)

    def replace(name: str) -> str:
        try:
            return pattern.sub(new, name)
        except (re.error, IndexError) as exc:
            raise ValueError(f"Not a replacement for {old!r}: {new!r} ({exc})") from exc

    return replace


def _common_parent(paths: Sequence[str]) -> str:
    """Return the deepest directory that contains every path in `paths`."""
    parents = [posixpath.dirname(normalize_path(path)) for path in paths]
    try:
        return os.path.commonpath(parents)
    except ValueError as exc:
        raise ValueError("Paths share no common directory; pass --root") from exc
