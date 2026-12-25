"""The commands that look at whole folders: `tree`, `stats` and `compare`."""

from __future__ import annotations

import argparse
import json

from crawler._cli.options import CommandHelp
from crawler._cli.options import Commands
from crawler._cli.options import make_crawler
from crawler._common.sizes import human_size

__all__ = ["register"]

_TREE_HELP = CommandHelp(
    arguments="[options]",
    summary="Print the directory tree of the root",
    details="Directories come first, and hidden entries are shown.",
    examples=(
        "crawler tree",
        "crawler tree --root ~/Projects --max-depth 2 --show-size",
        "crawler tree --hide-hidden --quiet --write-to tree.md",
    ),
)
_STATS_HELP = CommandHelp(
    arguments="[options]",
    summary="Print the file count and sizes by category and extension",
    details="Use --ignore-dir to leave directories out.",
    examples=(
        "crawler stats --root ~/Downloads",
        "crawler stats --ignore-dir .venv --json",
    ),
)
_COMPARE_HELP = CommandHelp(
    arguments="DIR [options]",
    summary="Compare the root with another directory, by place and content",
    details=(
        "Prints files that are missing in DIR, extra files that are only in DIR, and "
        "files with different content. The exit status is 1 when anything differs."
    ),
    examples=(
        "crawler compare E:/backup --root D:/project",
        "crawler compare E:/backup --root D:/project --default-ignores --json",
    ),
)


def register(commands: Commands) -> None:
    """Add the commands `tree`, `stats` and `compare`."""
    tree = commands.add("tree", _run_tree, _TREE_HELP)
    tree.add_argument(
        "--max-depth", type=int, metavar="N", help="show N levels (default: all)"
    )
    tree.add_argument(
        "--hide-hidden", action="store_true", help="leave out names starting with '.'"
    )
    tree.add_argument(
        "--show-size", action="store_true", help="show the size of each file"
    )
    tree.add_argument(
        "--write-to", metavar="FILE", help="also write the tree to this Markdown file"
    )
    tree.add_argument(
        "--quiet", action="store_true", help="do not print the tree to the console"
    )

    stats = commands.add("stats", _run_stats, _STATS_HELP)
    stats.add_argument("--json", action="store_true", help="print JSON instead")

    compare = commands.add("compare", _run_compare, _COMPARE_HELP)
    compare.add_argument("other", metavar="DIR", help="directory to compare with")
    compare.add_argument("--json", action="store_true", help="print JSON instead")


def _run_tree(args: argparse.Namespace) -> None:
    drawing = make_crawler(args).tree(
        max_depth=args.max_depth,
        show_hidden=not args.hide_hidden,
        show_size=args.show_size,
        write_to=args.write_to,
    )
    if not args.quiet:
        print(drawing)


def _run_stats(args: argparse.Namespace) -> None:
    summary = make_crawler(args).stats()
    if args.json:
        print(json.dumps(summary.to_dict(), indent=2, ensure_ascii=False))
        return

    print(f"Root: {', '.join(summary.roots)}")
    print(f"Files: {summary.file_count}")
    print(f"Total size: {summary.total_size_human}")
    for title, tallies in (
        ("By category:", summary.by_category),
        ("By extension:", summary.by_extension),
    ):
        print(title)
        for name, tally in tallies.items():
            size = human_size(tally.size)
            print(f"  {name:15s} count={tally.count:<6d} size={size}")


def _run_compare(args: argparse.Namespace) -> int:
    result = make_crawler(args).compare(args.other)
    groups = {
        "missing": result.missing,
        "extra": result.extra,
        "different": result.different,
    }
    if args.json:
        print(json.dumps(groups, indent=2, ensure_ascii=False))
    else:
        for kind, paths in groups.items():
            for path in paths:
                print(f"{kind}: {path}")
    return 0 if result.is_same else 1
