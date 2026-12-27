"""The commands for source code: `strip`, `join` and `split`."""

from __future__ import annotations

import argparse
import logging

from crawler._cli.chain import read_input_paths
from crawler._cli.options import CommandHelp
from crawler._cli.options import Commands
from crawler._cli.options import add_dry_run
from crawler._cli.options import add_if_exists
from crawler._cli.options import make_crawler
from crawler._cli.options import print_lines
from crawler._common.defaults import DEFAULT_BUNDLE_EXTRA_FILES
from crawler._crawler import Crawler
from crawler._exceptions import IncompleteError

__all__ = ["register"]

logger = logging.getLogger(__name__)

_STRIP_HELP = CommandHelp(
    arguments="[FILE ...] [options]",
    summary="Strip comments and docstrings from Python files",
    details=(
        "Afterward imports are sorted with isort and code is formatted with Black, "
        "which need 'pip install folder-crawler[python]'. A .bak copy of each changed "
        "file is kept. Without FILE, piped paths are used, or else every .py file "
        "below the root outside .git and environments. Prints the changed files."
    ),
    examples=(
        "crawler strip --dry-run",
        "crawler strip app/main.py --no-docstrings --no-backup",
        "crawler find --ext py --name _test | crawler strip --no-format",
    ),
)
_JOIN_HELP = CommandHelp(
    arguments="BUNDLE [options]",
    summary="Bundle the text files below the root into one file",
    details=(
        "Binary files, .git and Python environments are left out. "
        "'crawler split' rebuilds the files."
    ),
    examples=(
        "crawler join bundle.txt",
        "crawler join bundle.txt --ext .py .toml --ignore-dir tests",
    ),
)
_SPLIT_HELP = CommandHelp(
    arguments="BUNDLE --to DIR [options]",
    summary="Rebuild the files of a bundle made by join",
    details=(
        "Paths that would leave the target directory are refused. Prints the "
        "restored paths."
    ),
    examples=("crawler split bundle.txt --to restored",),
)


def register(commands: Commands) -> None:
    """Add the commands for source code."""
    strip = commands.add("strip", _run_strip, _STRIP_HELP)
    strip.add_argument("files", nargs="*", metavar="FILE", help="files to strip")
    strip.add_argument("--no-comments", action="store_true", help="keep comments")
    strip.add_argument("--no-docstrings", action="store_true", help="keep docstrings")
    strip.add_argument(
        "--no-sort-imports", action="store_true", help="do not sort imports with isort"
    )
    strip.add_argument(
        "--no-format", action="store_true", help="do not format with Black"
    )
    strip.add_argument("--no-backup", action="store_true", help="write no .bak files")
    add_dry_run(strip)

    join = commands.add("join", _run_join, _JOIN_HELP)
    join.add_argument("output_file", metavar="BUNDLE", help="file to write")
    join.add_argument(
        "--ext",
        "--extensions",
        dest="extensions",
        nargs="+",
        metavar="EXT",
        help="only these extensions (default: every text file)",
    )
    extra_names = ", ".join(DEFAULT_BUNDLE_EXTRA_FILES)
    join.add_argument(
        "--extra-file",
        action="append",
        metavar="NAME",
        help=(
            "with --ext, also bundle files with this exact name; repeat for more "
            f"(default: {extra_names})"
        ),
    )

    split = commands.add("split", _run_split, _SPLIT_HELP)
    split.add_argument("bundle_file", metavar="BUNDLE", help="bundle to read")
    split.add_argument(
        "--to",
        required=True,
        dest="destination",
        metavar="DIR",
        help="directory to write the files to",
    )
    add_if_exists(split)


def _run_strip(args: argparse.Namespace) -> dict[str, str]:
    paths = read_input_paths(args.files)
    if paths == []:
        logger.info("No paths were piped in, nothing to strip")
        return {}
    try:
        changed = make_crawler(args).strip(
            paths,
            comments=not args.no_comments,
            docstrings=not args.no_docstrings,
            sort_imports=not args.no_sort_imports,
            format=not args.no_format,
            backup_suffix=None if args.no_backup else ".bak",
            dry_run=args.dry_run,
        )
    except IncompleteError as exc:
        print_lines(exc.done)
        return exc.failed
    print_lines(changed)
    return {}


def _run_join(args: argparse.Namespace) -> None:
    make_crawler(args).join(
        args.output_file,
        extensions=args.extensions,
        extra_files=args.extra_file or DEFAULT_BUNDLE_EXTRA_FILES,
    )


def _run_split(args: argparse.Namespace) -> dict[str, str]:
    try:
        restored = Crawler.split(
            args.bundle_file, args.destination, if_exists=args.if_exists
        )
    except IncompleteError as exc:
        print_lines(exc.done)
        return exc.failed
    print_lines(restored)
    return {}
