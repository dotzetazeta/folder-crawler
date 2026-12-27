"""The commands that change files: `move`, `copy`, `rename`, `remove` and `undo`."""

from __future__ import annotations

import argparse
from typing import get_args

from crawler._cli.chain import Chain
from crawler._cli.chain import Step
from crawler._cli.chain import add_chain_options
from crawler._cli.chain import required_input
from crawler._cli.journal import Change
from crawler._cli.journal import read_changes
from crawler._cli.journal import write_changes
from crawler._cli.options import CommandHelp
from crawler._cli.options import Commands
from crawler._cli.options import add_dry_run
from crawler._cli.options import add_to_trash
from crawler._cli.options import make_crawler
from crawler._cli.options import print_lines
from crawler._common.names import NameCase
from crawler._exceptions import IncompleteError

__all__ = ["register"]

_MOVE_HELP = CommandHelp(
    arguments="[FILE ...] --to DIR [options]",
    summary="Move files into a directory",
    details=(
        "The directory is created when missing. Without FILE, the paths are read from "
        "standard input. Prints the new paths. When a name is taken, nothing is moved "
        "unless --if-exists says what to do. 'crawler undo' takes the move back."
    ),
    examples=(
        "crawler move a.txt b.txt --to ~/Sorted",
        "crawler move a/mail.pst b/mail.pst --to E:/Mail --if-exists rename",
        "crawler find --category images | crawler move --to F:/photos \\",
        '    --subfolder "{taken:%Y/%m}"',
        'crawler find --move-to sorted --subfolder "{category}" --dry-run',
    ),
)
_COPY_HELP = CommandHelp(
    arguments="[FILE ...] --to DIR [options]",
    summary="Copy files into a directory",
    details=(
        "The directory is created when missing, and copies keep their modification "
        "times. Without FILE, the paths are read from standard input. Prints the "
        "paths of the copies. When a name is taken, nothing is copied unless "
        "--if-exists says what to do."
    ),
    examples=(
        "crawler copy a.txt b.txt --to ~/Backup",
        "crawler copy report.docx --to ~/Shared --if-exists overwrite --dry-run",
        "crawler find --root src --modified-after 2024-01-01 --copy-to E:/backup \\",
        '    --subfolder "{folder}" --if-exists overwrite',
    ),
)
_REMOVE_HELP = CommandHelp(
    arguments="[PATH ...] [options]",
    summary="Delete files or directories",
    details=(
        "They are deleted for good unless you add --to-trash, so try --dry-run "
        "first. Without PATH, the paths are read from standard input. Prints the "
        "removed paths."
    ),
    examples=(
        "crawler remove old.zip build --dry-run",
        "crawler remove old.zip --to-trash",
        "crawler find --ext log --root D:/ | crawler remove",
    ),
)
_RENAME_HELP = CommandHelp(
    arguments="[FILE ...] (--to PATTERN | --replace OLD NEW) [options]",
    summary="Rename files with a pattern, or by replacing text in their names",
    details=(
        "PATTERN can use {name}, {extension}, {number}, {modified}, {taken}, {folder} "
        "and {category}; numbers count the files in their order. Without FILE, the "
        "paths are read from standard input. Prints the paths after renaming. "
        "'crawler undo' takes it back."
    ),
    examples=(
        "crawler rename --replace IMG_ photo_ IMG_001.jpg IMG_002.jpg",
        'crawler rename "my file.txt" --replace "\\s+" _ --replace-regex',
        "crawler find --ext pdf --sort-by date | crawler rename \\",
        '    --to "{modified:%Y-%m-%d} scan-{number:03}{extension}"',
    ),
)
_RENAME_CASE_HELP = CommandHelp(
    arguments="[FILE ...] --to {snake,camel,pascal} [options]",
    summary="Rename files to snake_case, camelCase or PascalCase",
    details=(
        "Only the name before the extension changes. Without FILE, the paths "
        "are read from standard input. Prints the paths after renaming."
    ),
    examples=(
        "crawler rename-case myReport.pdf --to snake      # my_report.pdf",
        "crawler rename-case user_notes.txt --to camel    # userNotes.txt",
        "crawler rename-case user_notes.txt --to pascal   # UserNotes.txt",
        "crawler find --ext py | crawler rename-case --to snake",
    ),
)
_UNDO_HELP = CommandHelp(
    arguments="[options]",
    summary="Take back the last move or rename of this command line",
    details=(
        "Works for move, rename, rename-case and the chain steps like them, also "
        "after the window was closed; use it again for the change before that. "
        "Copies, deleted files and files that were overwritten are not restored. "
        "Prints the paths after the change."
    ),
    examples=("crawler undo --dry-run", "crawler undo"),
)


def register(commands: Commands) -> None:
    """Add the commands that change files."""
    for name, handler, command_help in (
        ("move", _run_move, _MOVE_HELP),
        ("copy", _run_copy, _COPY_HELP),
    ):
        command = commands.add(name, handler, command_help)
        command.add_argument("files", nargs="*", metavar="FILE", help="files to take")
        command.add_argument(
            "--to",
            required=True,
            dest="destination",
            metavar="DIR",
            help="target directory",
        )
        add_chain_options(command)

    remove = commands.add("remove", _run_remove, _REMOVE_HELP)
    remove.add_argument("files", nargs="*", metavar="PATH", help="paths to delete")
    add_to_trash(remove)
    add_dry_run(remove)

    rename = commands.add("rename", _run_rename, _RENAME_HELP)
    rename.add_argument("files", nargs="*", metavar="FILE", help="files to rename")
    rename.add_argument("--to", dest="name", metavar="PATTERN", help="the new name")
    add_chain_options(rename)

    rename_case = commands.add("rename-case", _run_rename_case, _RENAME_CASE_HELP)
    rename_case.add_argument("files", nargs="*", metavar="FILE", help="files to rename")
    rename_case.add_argument(
        "--to",
        required=True,
        choices=get_args(NameCase),
        dest="case",
        help="the new naming style",
    )
    add_chain_options(rename_case)

    undo = commands.add("undo", _run_undo, _UNDO_HELP)
    add_dry_run(undo)


def _run_steps(args: argparse.Namespace, first_step: Step | None) -> dict[str, str]:
    """Run the step of the command and those chained to it; return the failures."""
    paths = required_input(args.files)
    steps = list(args.steps)
    if first_step is not None:
        steps.insert(0, first_step)
    chain = Chain(args)
    print_lines(chain.run(paths, steps))
    return chain.failures


def _run_move(args: argparse.Namespace) -> dict[str, str]:
    return _run_steps(args, Step("move", (args.destination,)))


def _run_copy(args: argparse.Namespace) -> dict[str, str]:
    return _run_steps(args, Step("copy", (args.destination,)))


def _run_rename(args: argparse.Namespace) -> dict[str, str]:
    if args.name is not None:
        return _run_steps(args, Step("rename", (args.name,)))
    if not args.steps or args.steps[0].name != "replace":
        raise ValueError("Give the new name with --to PATTERN or --replace OLD NEW")
    return _run_steps(args, None)


def _run_rename_case(args: argparse.Namespace) -> dict[str, str]:
    return _run_steps(args, Step("rename-case", (args.case,)))


def _run_remove(args: argparse.Namespace) -> dict[str, str]:
    paths = required_input(args.files)
    removed: list[str] = []
    failures: dict[str, str] = {}
    try:
        removed = make_crawler(args).remove(
            paths, to_trash=args.to_trash, dry_run=args.dry_run
        )
    except IncompleteError as exc:
        removed, failures = exc.done, exc.failed
    print_lines(removed)
    return failures


def _run_undo(args: argparse.Namespace) -> dict[str, str]:
    changes = read_changes()
    if not changes:
        raise ValueError("There is no move or rename to undo")
    crawler = make_crawler(args)
    crawler.last_change = changes[-1]["moved"]
    failures: dict[str, str] = {}
    try:
        undone = crawler.undo(dry_run=args.dry_run)
    except IncompleteError as exc:
        undone, failures = exc.done, exc.failed
    print_lines(list(undone.values()))
    if not args.dry_run:
        rest = changes[:-1]
        if failures:
            rest.append(Change(at=changes[-1]["at"], moved=crawler.last_change))
        write_changes(rest)
    return failures
