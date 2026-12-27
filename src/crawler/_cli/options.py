"""What the commands share: global options, help texts and common switches."""

from __future__ import annotations

import argparse
import sys
import textwrap
from collections.abc import Callable
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TypeAlias
from typing import get_args

from crawler._common.changes import IfExists
from crawler._common.defaults import DEFAULT_IGNORE_DIRS
from crawler._crawler import Crawler
from crawler._scan.sorting import SORT_BY_CHOICES
from crawler._scan.sorting import SORT_ORDER_CHOICES

__all__ = [
    "CommandHelp",
    "Commands",
    "add_dry_run",
    "add_global_options",
    "add_if_exists",
    "add_to_trash",
    "fill_global_defaults",
    "make_crawler",
    "print_lines",
    "should_show_progress",
    "wrap",
]

# Descriptions are wrapped by hand because the raw formatter keeps the line
# breaks of the examples.
_HELP_WIDTH = 79

Subparsers: TypeAlias = "argparse._SubParsersAction[argparse.ArgumentParser]"
# A handler returns an exit status, or what it could not process with the reasons.
Handler: TypeAlias = Callable[[argparse.Namespace], int | dict[str, str] | None]


@dataclass(frozen=True)
class CommandHelp:
    """The texts that `crawler COMMAND -h` shows for one command."""

    arguments: str
    summary: str
    details: str
    examples: tuple[str, ...]


class Commands:
    """Register commands that all accept the global options."""

    def __init__(
        self, subparsers: Subparsers, global_options: argparse.ArgumentParser
    ) -> None:
        self._subparsers = subparsers
        self._global_options = global_options

    def add(
        self, name: str, handler: Handler, command_help: CommandHelp
    ) -> argparse.ArgumentParser:
        """Add the command `name`, which runs `handler`, and return its parser."""
        examples = "\n".join(f"  {example}" for example in command_help.examples)
        command = self._subparsers.add_parser(
            name,
            help=command_help.summary,
            usage=f"crawler {name} {command_help.arguments}".rstrip(),
            description=wrap(f"{command_help.summary}. {command_help.details}"),
            epilog=f"examples:\n{examples}",
            formatter_class=argparse.RawDescriptionHelpFormatter,
            parents=[self._global_options],
        )
        command.set_defaults(handler=handler)
        return command


def wrap(text: str) -> str:
    """Return `text` broken into lines for a terminal."""
    return textwrap.fill(text, width=_HELP_WIDTH)


def print_lines(lines: Sequence[str]) -> None:
    """Print each line to standard output."""
    for line in lines:
        print(line)


def make_crawler(args: argparse.Namespace, *roots: str) -> Crawler:
    """Return a `Crawler` with the global options, for `roots` or those of --root."""
    ignore_dirs = list(args.ignore_dir or ())
    if args.default_ignores:
        ignore_dirs.extend(DEFAULT_IGNORE_DIRS)
    return Crawler(
        *(roots or args.root or ()),
        recursive=not args.no_recursive,
        ignore_dirs=ignore_dirs,
        follow_symlinks=args.follow_symlinks,
        sort_by=args.sort_by,
        sort_order=args.sort_order,
        show_progress=should_show_progress(args),
    )


def should_show_progress(args: argparse.Namespace) -> bool:
    """Return whether to show progress meters: on a terminal, unless turned off."""
    return not args.no_progress and sys.stderr.isatty()


def fill_global_defaults(args: argparse.Namespace) -> None:
    """Set the global options that were not given anywhere on the line.

    The options suppress their own defaults, because a default set while
    parsing COMMAND would overwrite a value given before COMMAND.
    """
    defaults: dict[str, object] = {
        "root": None,
        "no_recursive": False,
        "ignore_dir": None,
        "default_ignores": False,
        "follow_symlinks": False,
        "sort_by": "name",
        "sort_order": "asc",
        "no_progress": False,
        "verbose": False,
    }
    for name, value in defaults.items():
        if not hasattr(args, name):
            setattr(args, name, value)


def add_global_options(parser: argparse.ArgumentParser) -> None:
    """Add the options that every command accepts."""
    group = parser.add_argument_group("global options (anywhere on the line)")
    group.add_argument(
        "--root",
        action="append",
        metavar="DIR",
        help="directory to work on; repeat for more (default: the current one)",
    )
    group.add_argument(
        "--no-recursive",
        action="store_true",
        help="look only at the top level of the root, not in subdirectories",
    )
    group.add_argument(
        "--ignore-dir",
        action="append",
        metavar="NAME",
        help="skip directories with this name; repeat for more (default: none)",
    )
    group.add_argument(
        "--default-ignores",
        action="store_true",
        help=f"skip the usual tool directories: {', '.join(DEFAULT_IGNORE_DIRS)}",
    )
    group.add_argument(
        "--follow-symlinks",
        action="store_true",
        help="enter symlinked directories (default: skip them)",
    )
    group.add_argument(
        "--sort-by",
        choices=SORT_BY_CHOICES,
        help="order of listed files (default: name)",
    )
    group.add_argument(
        "--sort-order",
        choices=SORT_ORDER_CHOICES,
        help="ascending or descending (default: asc)",
    )
    group.add_argument(
        "--no-progress",
        action="store_true",
        help="never show progress meters (default: shown on a terminal)",
    )
    group.add_argument(
        "-v", "--verbose", action="store_true", help="also log debug messages"
    )


def add_dry_run(command: argparse.ArgumentParser) -> None:
    """Add `--dry-run`."""
    command.add_argument(
        "--dry-run",
        action="store_true",
        help="check everything and log what would change, but change nothing",
    )


def add_if_exists(
    command: argparse.ArgumentParser, choices: Sequence[str] = get_args(IfExists)
) -> None:
    """Add `--if-exists` with the ways to treat a name that is taken."""
    command.add_argument(
        "--if-exists",
        choices=choices,
        default="error",
        help=(
            "when a new name is taken: stop with an error, skip the file, overwrite "
            "the existing one, or rename the new one to name-01 (default: %(default)s)"
        ),
    )


def add_to_trash(command: argparse.ArgumentParser) -> None:
    """Add `--to-trash`."""
    command.add_argument(
        "--to-trash",
        action="store_true",
        help="move to the recycle bin instead of deleting for good",
    )
