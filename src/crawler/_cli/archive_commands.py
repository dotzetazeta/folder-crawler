"""The commands `compress` and `extract`."""

from __future__ import annotations

import argparse

from crawler._cli.chain import Chain
from crawler._cli.chain import Step
from crawler._cli.chain import add_chain_options
from crawler._cli.chain import read_input_paths
from crawler._cli.options import CommandHelp
from crawler._cli.options import Commands
from crawler._cli.options import make_crawler
from crawler._cli.options import print_lines
from crawler._cli.options import should_show_progress
from crawler._exceptions import IncompleteError
from crawler._pack.compression import extract

__all__ = ["register"]

_COMPRESS_HELP = CommandHelp(
    arguments="ARCHIVE [SOURCE ...] [options]",
    summary="Create a .zip, .tar.gz (.tgz) or .gz file",
    details=(
        "ARCHIVE comes first, then the files and directories to put in it; "
        "without SOURCE, piped paths are used, or else the root. The extension "
        "of ARCHIVE picks the format, and a .gz file holds one file. Names in "
        "the archive are relative to --root when given, or else to the folder "
        "that holds all sources. --remove-originals deletes the files after the "
        "archive was read back and compared with them. Prints the archive path."
    ),
    examples=(
        "crawler compress src.tar.gz src tests",
        "crawler compress backup.zip report.pdf photos",
        "crawler compress server.log.gz server.log --remove-originals",
        "crawler compress app.zip --root ~/Projects/app --default-ignores",
        "crawler find --ext docx | crawler compress docs.zip --move-to F:/archive",
    ),
)
_EXTRACT_HELP = CommandHelp(
    arguments="ARCHIVE [--to DIR] [options]",
    summary="Extract a .zip, .tar.gz (.tgz), .gz or .7z file",
    details=(
        "Members that would land outside the target directory are refused, and "
        "links are left out. Files that exist already are kept and reported. "
        "Extraction stops past 16 GB, 100,000 members or a 200 to 1 compression "
        "ratio, which catches zip bombs. A .7z file needs the extra 7z: "
        'pip install "folder-crawler[7z]". Prints the extracted files.'
    ),
    examples=(
        "crawler extract src.tar.gz --to restored",
        "crawler extract backup.zip --if-exists overwrite",
        "crawler extract backup.zip --member docs/plan.txt --to .",
        "crawler extract photos.zip --to tmp --rename-case snake",
        "crawler extract disk-image.tar.gz --to E:/restore --max-size 80GB",
    ),
)


def register(commands: Commands) -> None:
    """Add the commands `compress` and `extract`."""
    compress = commands.add("compress", _run_compress, _COMPRESS_HELP)
    compress.add_argument("archive", metavar="ARCHIVE", help="archive to create")
    compress.add_argument(
        "sources", nargs="*", metavar="SOURCE", help="files and directories to add"
    )
    add_chain_options(compress)

    extract_command = commands.add("extract", _run_extract, _EXTRACT_HELP)
    extract_command.add_argument("archive", metavar="ARCHIVE", help="file to extract")
    extract_command.add_argument(
        "--to",
        dest="destination",
        metavar="DIR",
        help="target directory (default: next to ARCHIVE)",
    )
    extract_command.add_argument(
        "--member",
        action="append",
        metavar="NAME",
        help="extract only this file, named as in the archive; repeat for more",
    )
    extract_command.add_argument(
        "--max-size", metavar="SIZE", help="allow this much instead of 16 GB"
    )
    extract_command.add_argument(
        "--no-limits",
        action="store_true",
        help="extract archives of any size and compression ratio",
    )
    add_chain_options(extract_command)


def _run_compress(args: argparse.Namespace) -> dict[str, str]:
    paths = read_input_paths(args.sources)
    if paths is None:
        paths = list(make_crawler(args).roots)
        args.root = paths
    if not paths:
        raise ValueError(
            "Nothing was piped in, so there is nothing to compress; "
            "to pack a directory, name it: crawler compress ARCHIVE DIR"
        )
    chain = Chain(args)
    print_lines(chain.run(paths, [Step("compress", (args.archive,)), *args.steps]))
    return chain.failures


def _run_extract(args: argparse.Namespace) -> dict[str, str]:
    failures: dict[str, str] = {}
    if args.dry_run:
        raise ValueError(
            "extract has no dry run; 'crawler find --inside-archives' lists"
        )
    try:
        extracted = extract(
            args.archive,
            args.destination,
            members=args.member,
            if_exists=args.if_exists,
            max_size=args.max_size,
            limits=not args.no_limits,
            show_progress=should_show_progress(args),
        )
    except IncompleteError as exc:
        extracted, failures = exc.done, exc.failed
    chain = Chain(args)
    print_lines(chain.run(extracted, args.steps))
    return {**failures, **chain.failures}
