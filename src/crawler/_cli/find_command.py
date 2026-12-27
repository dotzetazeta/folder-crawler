"""The command `find`: list files as paths or as a table, and act on them."""

from __future__ import annotations

import argparse
import csv
import io
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from crawler._cli.chain import Chain
from crawler._cli.chain import add_chain_options
from crawler._cli.options import CommandHelp
from crawler._cli.options import Commands
from crawler._cli.options import make_crawler
from crawler._common.atomic import write_text_atomic
from crawler._common.categories import CATEGORIES
from crawler._common.paths import normalize_path
from crawler._exceptions import IncompleteError
from crawler._find.in_archives import ArchivedFile

__all__ = ["register"]

_FORMATS = ("paths", "csv", "json")
_Row = dict[str, object]

_HELP = CommandHelp(
    arguments="[PATTERN] [options]",
    summary="List files, optionally filtered, and act on them",
    details=(
        "Without filters every file is listed. Each filter you add must match. "
        "PATTERN is a file name pattern such as '*.pdf'; with a / it is compared with "
        "the end of the path, and ** crosses directories. The paths go to standard "
        "output, ready for a pipe, or to the chain steps below."
    ),
    examples=(
        "crawler find --root ~/Downloads",
        'crawler find "*.pdf" --modified-after 2024-01-01',
        "crawler find --category images video --min-size 10MB --sort-by size",
        'crawler find "old/temp/**" --root D:/ --root E:/ --ignore-case',
        'crawler find --ext log txt --contains "disk full"',
        'crawler find --ext docx --property "Author=*Acme*"',
        "crawler find --category documents --format csv --write-to files.csv",
        "crawler find --name invoice --inside-archives",
        "crawler find --ext log --root D:/ --remove --dry-run",
        'crawler find "invoice_*.docx" --compress invoices.zip --move-to F:/archive',
        "crawler find --ext pst ost --copy-to E:/Mail --if-exists rename",
        "crawler find --ext tmp | crawler remove",
    ),
)


def register(commands: Commands) -> None:
    """Add the command `find`."""
    command = commands.add("find", _run, _HELP)
    command.add_argument(
        "pattern", nargs="?", metavar="PATTERN", help="file name pattern, in quotes"
    )
    _add_filters(command)
    output = command.add_argument_group("output")
    output.add_argument(
        "--format",
        choices=_FORMATS,
        default="paths",
        help="print paths, or a table with size, date and category (default: paths)",
    )
    output.add_argument(
        "--show-property",
        action="append",
        metavar="NAME",
        help="add this property to the table, read with ExifTool; repeat for more",
    )
    output.add_argument(
        "--inside-archives",
        action="store_true",
        help="list matching files inside zip, tar.gz, gz and 7z files instead",
    )
    output.add_argument(
        "--write-to", metavar="FILE", help="also write the output to this file"
    )
    output.add_argument("--quiet", action="store_true", help="print nothing")
    add_chain_options(command)


def _add_filters(command: argparse.ArgumentParser) -> None:
    filters = command.add_argument_group("filters (all optional)")
    filters.add_argument("--name", metavar="TEXT", help="part of the file name")
    filters.add_argument(
        "--ext",
        "--extensions",
        dest="extensions",
        nargs="+",
        metavar="EXT",
        help="extensions; the dot is optional",
    )
    filters.add_argument(
        "--category", nargs="+", choices=CATEGORIES, help="file categories"
    )
    filters.add_argument(
        "--regex",
        metavar="REGEX",
        help="regular expression searched in the full path, written with /",
    )
    filters.add_argument(
        "-i",
        "--ignore-case",
        action="store_true",
        help="match PATTERN and --regex without regard to case",
    )
    filters.add_argument(
        "--modified-after", metavar="DATE", help="modified on or after YYYY-MM-DD"
    )
    filters.add_argument(
        "--modified-before", metavar="DATE", help="modified on or before YYYY-MM-DD"
    )
    filters.add_argument("--min-size", metavar="SIZE", help="such as 500, 10KB or 2GB")
    filters.add_argument("--max-size", metavar="SIZE", help="such as 500, 10KB or 2GB")
    filters.add_argument(
        "--contains", metavar="TEXT", help="text in the file; binary files have none"
    )
    filters.add_argument(
        "--property",
        action="append",
        metavar="NAME=PATTERN",
        help="property such as 'Author=*Acme*', read with ExifTool; repeat for more",
    )


def _run(args: argparse.Namespace) -> dict[str, str]:
    if args.show_property and args.format == "paths":
        raise ValueError("--show-property needs --format csv or --format json")
    if args.inside_archives:
        return _run_inside_archives(args)
    crawler = make_crawler(args)
    found = crawler.find(
        args.pattern,
        **_name_criteria(args),
        contains=args.contains,
        properties=_parse_properties(args.property),
    )
    chain = Chain(args)
    result = chain.run(found, args.steps)
    if args.format == "paths":
        _write_output(args, "".join(f"{path}\n" for path in result))
        return chain.failures
    # After a dry run the new paths do not exist, so the table shows the files found.
    listed = found if args.dry_run else result
    rows: list[_Row] = []
    names = args.show_property or ()
    for info in crawler.file_info(listed, properties=names):
        rows.append(
            {
                "path": info.path,
                "size": info.size,
                "modified": info.modified.isoformat(sep=" ", timespec="seconds"),
                "category": info.category,
                **info.properties,
            }
        )
    _write_table(args, rows, ["path", "size", "modified", "category", *names])
    return chain.failures


def _run_inside_archives(args: argparse.Namespace) -> dict[str, str]:
    if args.steps or args.contains or args.property or args.show_property:
        raise ValueError(
            "--inside-archives only lists files; take them out with "
            "'crawler extract ARCHIVE --member NAME' first"
        )
    failures: dict[str, str] = {}
    try:
        found = make_crawler(args).find_in_archives(
            args.pattern, **_name_criteria(args)
        )
    except IncompleteError as exc:
        found, failures = exc.done, exc.failed
    if args.format == "paths":
        lines = [f"{item.archive}!/{item.name}\n" for item in found]
        _write_output(args, "".join(lines))
        return failures
    rows = [_archived_row(item) for item in found]
    _write_table(args, rows, ["archive", "name", "size", "modified"])
    return failures


def _archived_row(item: ArchivedFile) -> _Row:
    return {
        "archive": item.archive,
        "name": item.name,
        "size": item.size,
        "modified": item.modified.isoformat(sep=" ", timespec="seconds"),
    }


def _name_criteria(args: argparse.Namespace) -> dict[str, Any]:
    """Return the criteria that also apply to files inside archives."""
    names = (
        "name",
        "extensions",
        "category",
        "regex",
        "ignore_case",
        "min_size",
        "max_size",
        "modified_after",
        "modified_before",
    )
    return {name: getattr(args, name) for name in names}


def _parse_properties(pairs: Sequence[str] | None) -> dict[str, str] | None:
    if pairs is None:
        return None
    wanted: dict[str, str] = {}
    for pair in pairs:
        name, equals, pattern = pair.partition("=")
        if not name or not equals:
            raise ValueError(f"--property must be NAME=PATTERN, not {pair!r}")
        wanted[name] = pattern
    return wanted


def _write_table(
    args: argparse.Namespace, rows: Sequence[_Row], columns: Sequence[str]
) -> None:
    """Write the rows as CSV or JSON, with an empty cell for a missing property."""
    if args.format == "json":
        text = json.dumps(list(rows), ensure_ascii=False, indent=2)
        _write_output(args, f"{text}\n")
        return
    names = list(dict.fromkeys(columns))
    for row in rows:
        # ExifTool spells a property its own way, such as Author for author.
        names.extend(name for name in row if name not in names)
    table = io.StringIO()
    writer = csv.DictWriter(table, _drop_respelled(names, rows), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    _write_output(args, table.getvalue(), encoding="utf-8-sig")


def _drop_respelled(names: Sequence[str], rows: Sequence[_Row]) -> list[str]:
    """Return `names` without `author` when the rows have `Author`."""
    used = set[str]().union(*rows)
    respelled = {name.lower() for name in used}
    kept: list[str] = []
    for name in names:
        if name in used or name.lower() not in respelled:
            kept.append(name)
    return kept


def _write_output(
    args: argparse.Namespace, text: str, *, encoding: str = "utf-8"
) -> None:
    """Print `text` and write it to the file of `--write-to`.

    Excel only reads a CSV file as UTF-8 when it starts with a mark (`utf-8-sig`).
    """
    if args.write_to:
        write_text_atomic(Path(normalize_path(args.write_to)), text, encoding=encoding)
    if not args.quiet:
        sys.stdout.write(text)
