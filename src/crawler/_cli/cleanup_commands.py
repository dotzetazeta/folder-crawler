"""The commands `dedupe`, `clean-cache` and `remove-empty-dirs`."""

from __future__ import annotations

import argparse
from typing import get_args

from crawler._cli.options import CommandHelp
from crawler._cli.options import Commands
from crawler._cli.options import add_dry_run
from crawler._cli.options import add_to_trash
from crawler._cli.options import make_crawler
from crawler._cli.options import print_lines
from crawler._common.defaults import DEFAULT_CACHE_DIR_PATTERNS
from crawler._common.defaults import DEFAULT_CACHE_FILE_PATTERNS
from crawler._common.sizes import human_size
from crawler._compare.duplicates import DuplicateBy
from crawler._compare.duplicates import DuplicateGroup
from crawler._compare.duplicates import Keep
from crawler._crawler import Crawler
from crawler._exceptions import IncompleteError
from crawler._scan.protection import ProtectedPaths

__all__ = ["register"]

_DEDUPE_HELP = CommandHelp(
    arguments="[options]",
    summary="List duplicate files and optionally remove them",
    details=(
        "Groups that waste the most space come first. --remove deletes all but one "
        "file of each group, and never files in .git or Python environments. "
        "--extras prints only the files that --remove would delete, for a pipe."
    ),
    examples=(
        "crawler dedupe --root ~/Pictures",
        "crawler dedupe --by name",
        "crawler dedupe --remove --dry-run",
        "crawler dedupe --remove --keep newest --to-trash",
        "crawler dedupe --root E:/phone --copies-of D:/photos --remove",
        "crawler dedupe --extras | crawler move --to quarantine --if-exists rename",
    ),
)
_CLEAN_CACHE_HELP = CommandHelp(
    arguments="[options]",
    summary="Remove cache directories and junk files",
    details=(
        f"That means {', '.join(DEFAULT_CACHE_DIR_PATTERNS)}, "
        f"{', '.join(DEFAULT_CACHE_FILE_PATTERNS)}. It never enters .git, "
        "site-packages or Python environments (directories with pyvenv.cfg or "
        "conda-meta), so virtual environments keep working. Prints the removed paths."
    ),
    examples=(
        "crawler clean-cache --dry-run",
        "crawler clean-cache --root ~/Projects",
    ),
)
_EMPTY_DIRS_HELP = CommandHelp(
    arguments="[options]",
    summary="Remove empty directories, deepest first",
    details=(
        "Directories inside .git or Python environments are left alone. Prints the "
        "removed paths."
    ),
    examples=("crawler remove-empty-dirs --dry-run",),
)


def register(commands: Commands) -> None:
    """Add the commands that clean up."""
    dedupe = commands.add("dedupe", _run_dedupe, _DEDUPE_HELP)
    dedupe.add_argument(
        "--by",
        choices=get_args(DuplicateBy),
        default="content",
        help="compare file content or only file names (default: %(default)s)",
    )
    dedupe.add_argument(
        "--copies-of",
        metavar="DIR",
        help="list only files that DIR has too, under any name; those in DIR stay",
    )
    output = dedupe.add_mutually_exclusive_group()
    output.add_argument(
        "--remove", action="store_true", help="delete all but one file per group"
    )
    output.add_argument(
        "--extras",
        action="store_true",
        help="print only the files that --remove would delete",
    )
    dedupe.add_argument(
        "--keep",
        choices=get_args(Keep),
        default="oldest",
        help=(
            "which file of a group stays; first and last follow --sort-by "
            "(default: %(default)s)"
        ),
    )
    add_to_trash(dedupe)
    add_dry_run(dedupe)

    clean_cache = commands.add("clean-cache", _run_clean_cache, _CLEAN_CACHE_HELP)
    add_dry_run(clean_cache)

    empty_dirs = commands.add(
        "remove-empty-dirs", _run_remove_empty_dirs, _EMPTY_DIRS_HELP
    )
    add_dry_run(empty_dirs)


def _run_dedupe(args: argparse.Namespace) -> dict[str, str]:
    if args.by == "name" and (args.remove or args.extras or args.copies_of):
        raise ValueError(
            "Files with the same name can differ; --remove, --extras and --copies-of "
            "need --by content"
        )
    crawler = make_crawler(args)
    if args.copies_of is None and not (args.extras or args.remove):
        _print_groups(crawler.find_duplicates(args.by))
        return {}
    try:
        removed = _remove_copies(crawler, args)
    except IncompleteError as exc:
        print_lines(exc.done)
        return exc.failed
    print_lines(removed)
    return {}


def _remove_copies(crawler: Crawler, args: argparse.Namespace) -> list[str]:
    """Delete the extra copies, or only return them without `--remove`."""
    to_trash, dry_run = args.to_trash, args.dry_run or not args.remove
    if args.copies_of is None:
        return crawler.remove_duplicates(
            keep=args.keep, to_trash=to_trash, dry_run=dry_run
        )
    copies = _find_removable_copies(crawler, args.copies_of)
    return crawler.remove(copies, to_trash=to_trash, dry_run=dry_run)


def _find_removable_copies(crawler: Crawler, folder: str) -> list[str]:
    """Return the copies of files in `folder`, without version control data."""
    protected = ProtectedPaths()
    copies: list[str] = []
    for path in crawler.find_copies_of(folder):
        if not protected.contains_file(path):
            copies.append(path)
    return copies


def _print_groups(groups: list[DuplicateGroup]) -> None:
    groups.sort(key=lambda group: group.wasted, reverse=True)
    for group in groups:
        title = f"{len(group.files)} files named {group.key}"
        if group.size is not None:
            size, wasted = human_size(group.size), human_size(group.wasted)
            title = f"{len(group.files)} files of {size}, {wasted} wasted"
        print(f"--- {title} ---")
        print_lines([f"  {path}" for path in group.files])


def _run_clean_cache(args: argparse.Namespace) -> dict[str, str]:
    try:
        print_lines(make_crawler(args).clean_cache(dry_run=args.dry_run))
    except IncompleteError as exc:
        print_lines(exc.done)
        return exc.failed
    return {}


def _run_remove_empty_dirs(args: argparse.Namespace) -> dict[str, str]:
    try:
        print_lines(make_crawler(args).remove_empty_dirs(dry_run=args.dry_run))
    except IncompleteError as exc:
        print_lines(exc.done)
        return exc.failed
    return {}
