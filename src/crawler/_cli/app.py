"""The `crawler` command: its parser, its exit status and how errors are shown."""

from __future__ import annotations

import argparse
import io
import logging
import sys
from collections.abc import Sequence

from crawler._cli import archive_commands
from crawler._cli import cleanup_commands
from crawler._cli import file_commands
from crawler._cli import find_command
from crawler._cli import folder_commands
from crawler._cli import python_commands
from crawler._cli.options import Commands
from crawler._cli.options import add_global_options
from crawler._cli.options import fill_global_defaults
from crawler._cli.options import wrap
from crawler._exceptions import CrawlerError
from crawler._version import __version__

__all__ = ["build_parser", "main"]

# Exit status of a process stopped by SIGINT, which shells report for Ctrl+C.
EXIT_INTERRUPTED = 130

_EPILOG = """\
Options can go anywhere after crawler, before or after COMMAND.

Chain commands with shell pipes: every command that takes paths reads them from
standard input when none are given, and prints the paths it produced.
  crawler find --ext log --root D:/ | crawler remove
  crawler find "invoice_*.docx" | crawler compress invoices.zip \\
      | crawler move --to F:/archive

Or chain steps inside one command with --move-to, --copy-to, --rename-to,
--replace, --rename-case, --compress and --remove. They run in the order given:
  crawler find --ext log --root D:/ --remove
  crawler find "invoice_*.docx" --compress invoices.zip --move-to F:/archive

The exit status is 0 when everything worked, 1 when something failed, 2 for a
wrong command line and 130 after Ctrl+C.

Run "crawler COMMAND -h" for the options and examples of one command.
"""


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command line interface and return the exit status."""
    args = build_parser().parse_args(argv)
    fill_global_defaults(args)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="[%(levelname)s] %(message)s",
    )
    _use_utf8_for_pipes()
    try:
        status: int | dict[str, str] | None = args.handler(args)
    except KeyboardInterrupt:
        print("crawler: interrupted", file=sys.stderr)
        return EXIT_INTERRUPTED
    except (CrawlerError, OSError, ValueError) as exc:
        print(f"crawler: error: {exc}", file=sys.stderr)
        return 1
    if isinstance(status, int):
        return status
    if status:
        _print_failures(status)
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Return the argument parser with every command registered."""
    global_options = argparse.ArgumentParser(
        add_help=False, argument_default=argparse.SUPPRESS
    )
    add_global_options(global_options)
    parser = argparse.ArgumentParser(
        prog="crawler",
        usage="crawler COMMAND [options] [arguments]",
        description=wrap(
            "Find, sort, rename, compare, clean and pack the files of a directory. "
            "Every file is included unless you ask to skip some."
        ),
        epilog=_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        parents=[global_options],
    )
    parser.add_argument("--version", action="version", version=f"crawler {__version__}")
    subparsers = parser.add_subparsers(
        dest="command",
        required=True,
        metavar="COMMAND",
        title="commands",
        prog="crawler",
    )
    commands = Commands(subparsers, global_options)
    find_command.register(commands)
    folder_commands.register(commands)
    file_commands.register(commands)
    archive_commands.register(commands)
    cleanup_commands.register(commands)
    python_commands.register(commands)
    return parser


def _print_failures(failures: dict[str, str]) -> None:
    print(f"crawler: error: {len(failures)} path(s) failed", file=sys.stderr)
    for path, reason in failures.items():
        print(f"  {path}: {reason}", file=sys.stderr)


def _use_utf8_for_pipes() -> None:
    """Exchange paths as UTF-8 through pipes, so any file name survives."""
    for stream in (sys.stdin, sys.stdout):
        if isinstance(stream, io.TextIOWrapper) and not stream.isatty():
            stream.reconfigure(encoding="utf-8")
