"""Command line interface: `python -m crawler` or the `crawler` console script."""

from __future__ import annotations

import argparse
import io
import json
import logging
import sys
import textwrap
from collections.abc import Callable
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TypeAlias

from crawler._archives import NO_EXTRACTION_LIMITS
from crawler._bundle import split_bundle
from crawler._categories import CATEGORIES
from crawler._compression import extract
from crawler._core import DEFAULT_BUNDLE_EXTRA_FILES
from crawler._core import Crawler
from crawler._defaults import DEFAULT_CACHE_DIR_PATTERNS
from crawler._defaults import DEFAULT_CACHE_FILE_PATTERNS
from crawler._defaults import DEFAULT_IGNORE_DIRS
from crawler._exceptions import CrawlerError
from crawler._filtering import FileFilter
from crawler._formatting import human_size
from crawler._naming import NAME_CASE_CHOICES
from crawler._pipeline import AppendStep
from crawler._pipeline import Step
from crawler._pipeline import StepSettings
from crawler._pipeline import read_input_paths
from crawler._pipeline import run_steps
from crawler._python_source import StripOptions
from crawler._scanning import ScanOptions
from crawler._sorting import SORT_BY_CHOICES
from crawler._sorting import SORT_ORDER_CHOICES
from crawler._version import __version__

__all__ = ["build_parser", "main"]

# Exit status of a process stopped by SIGINT, which shells report for Ctrl+C.
EXIT_INTERRUPTED = 130

# Descriptions are wrapped by hand because the raw formatter keeps the line
# breaks of the examples.
_HELP_WIDTH = 79

_USAGE = "crawler COMMAND [options] [arguments]"

Subparsers: TypeAlias = "argparse._SubParsersAction[argparse.ArgumentParser]"
Handler: TypeAlias = Callable[[argparse.Namespace], None]

_MAIN_EPILOG = """\
Options can go anywhere after crawler, before or after COMMAND.

Chain commands with shell pipes: every command that takes paths reads them from
standard input when none are given, and prints the paths it produced.
  crawler find --ext log --root D:/ | crawler remove
  crawler find --regex "invoice_.*\\.docx$" | crawler compress invoices.zip \\
      | crawler move --to F:/archive

Or chain steps inside one command with --remove, --move-to, --copy-to,
--compress, --rename and --rename-case. They run in the order given:
  crawler find --ext log --root D:/ --remove
  crawler find --regex "invoice_.*\\.docx$" --compress invoices.zip \\
      --move-to F:/archive

Run "crawler COMMAND -h" for the options and examples of one command.
"""

_CHAIN_HELP = (
    "These options run after the command, in the order given, each on the paths "
    "the step before produced. --compress hands on the archive."
)


@dataclass(frozen=True)
class _CommandHelp:
    """The texts that `crawler COMMAND -h` shows for one command."""

    summary: str
    details: str
    examples: tuple[str, ...]

    def epilog(self) -> str:
        lines = ["examples:"]
        for example in self.examples:
            lines.append(f"  {example}")
        return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command line interface and return the exit status."""
    args = build_parser().parse_args(argv)
    _fill_global_defaults(args)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="[%(levelname)s] %(message)s",
    )
    _use_utf8_for_pipes()
    try:
        args.handler(args)
    except KeyboardInterrupt:
        print("crawler: interrupted", file=sys.stderr)
        return EXIT_INTERRUPTED
    except (CrawlerError, OSError, ValueError) as exc:
        print(f"crawler: error: {exc}", file=sys.stderr)
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Return the argument parser with every command registered."""
    global_options = _build_global_options()
    parser = argparse.ArgumentParser(
        prog="crawler",
        usage=_USAGE,
        description=_wrap(
            "Scan, search, deduplicate, rename, clean, compress and bundle the files "
            "of a directory. Every file is included unless you ask to skip some."
        ),
        epilog=_MAIN_EPILOG,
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
    commands = _Commands(subparsers, global_options)
    commands.add_all()
    return parser


class _Commands:
    """Register every command with the shared global options."""

    def __init__(
        self, subparsers: Subparsers, global_options: argparse.ArgumentParser
    ) -> None:
        self._subparsers = subparsers
        self._global_options = global_options

    def add_all(self) -> None:
        _add_tree_command(self)
        _add_find_command(self)
        _add_stats_command(self)
        _add_cleanup_commands(self)
        _add_file_commands(self)
        _add_python_commands(self)
        _add_archive_commands(self)

    def add(
        self, name: str, handler: Handler, command_help: _CommandHelp
    ) -> argparse.ArgumentParser:
        command = self._subparsers.add_parser(
            name,
            help=command_help.summary,
            usage=f"crawler {name} [options]{_positional_usage(name)}",
            description=_wrap(f"{command_help.summary}. {command_help.details}"),
            epilog=command_help.epilog(),
            formatter_class=argparse.RawDescriptionHelpFormatter,
            parents=[self._global_options],
        )
        command.set_defaults(handler=handler)
        return command


def _positional_usage(name: str) -> str:
    positionals = {
        "move": " [FILE ...] --to DIR",
        "copy": " [FILE ...] --to DIR",
        "remove": " [PATH ...]",
        "rename": " PATTERN REPLACEMENT [FILE ...]",
        "rename-case": " [FILE ...] --to {snake,camel,pascal}",
        "strip": " [FILE ...]",
        "join": " BUNDLE",
        "split": " BUNDLE --out DIR",
        "compress": " ARCHIVE [SOURCE ...]",
        "extract": " ARCHIVE",
    }
    return positionals.get(name, "")


def _fill_global_defaults(args: argparse.Namespace) -> None:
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


def _build_global_options() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(add_help=False, argument_default=argparse.SUPPRESS)
    group = parser.add_argument_group("global options (anywhere on the line)")
    group.add_argument(
        "--root",
        metavar="DIR",
        help="directory to work on (default: the current directory)",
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
    ignored_names = ", ".join(DEFAULT_IGNORE_DIRS)
    group.add_argument(
        "--default-ignores",
        action="store_true",
        help=f"skip the usual tool directories: {ignored_names}",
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
    return parser


def _use_utf8_for_pipes() -> None:
    """Exchange paths as UTF-8 through pipes, so any file name survives."""
    for stream in (sys.stdin, sys.stdout):
        if isinstance(stream, io.TextIOWrapper) and not stream.isatty():
            stream.reconfigure(encoding="utf-8")


def _make_crawler(args: argparse.Namespace) -> Crawler:
    ignore_dirs = list(args.ignore_dir or ())
    if args.default_ignores:
        ignore_dirs.extend(DEFAULT_IGNORE_DIRS)
    options = ScanOptions(
        recursive=not args.no_recursive,
        ignore_dirs=ignore_dirs,
        follow_symlinks=args.follow_symlinks,
    )
    return Crawler(
        args.root,
        scan_options=options,
        sort_by=args.sort_by,
        sort_order=args.sort_order,
        show_progress=_should_show_progress(args),
    )


def _should_show_progress(args: argparse.Namespace) -> bool:
    return not args.no_progress and sys.stderr.isatty()


def _step_settings(args: argparse.Namespace) -> StepSettings:
    return StepSettings(
        overwrite=getattr(args, "overwrite", False),
        unique_names=getattr(args, "unique_names", False),
        dry_run=getattr(args, "dry_run", False),
        regex=getattr(args, "rename_regex", False),
        root=args.root,
    )


def _required_input(arguments: Sequence[str]) -> list[str]:
    paths = read_input_paths(arguments)
    if paths is None:
        raise ValueError("Give paths as arguments or pipe them in, one per line")
    return paths


def _run_chain(
    args: argparse.Namespace, paths: Sequence[str], first_step: Step | None
) -> list[str]:
    steps: list[Step] = []
    if first_step is not None:
        steps.append(first_step)
    steps.extend(args.steps)
    return run_steps(_make_crawler(args), paths, steps, _step_settings(args))


def _print_lines(lines: Sequence[str]) -> None:
    for line in lines:
        print(line)


def _run_tree(args: argparse.Namespace) -> None:
    crawler = _make_crawler(args)
    show_hidden = not args.hide_hidden
    if args.to_file:
        lines = crawler.write_tree(
            args.to_file,
            max_depth=args.max_depth,
            show_hidden=show_hidden,
            show_size=args.show_size,
        )
    else:
        lines = crawler.build_tree_lines(
            max_depth=args.max_depth, show_hidden=show_hidden, show_size=args.show_size
        )
    if not args.quiet:
        _print_lines(lines)


def _run_find(args: argparse.Namespace) -> None:
    filters = FileFilter(
        name=args.name,
        extensions=args.ext,
        category=args.category,
        glob=args.glob,
        regex=args.regex,
        ignore_case=args.ignore_case,
        modified_after=args.modified_after,
        modified_before=args.modified_before,
        min_size=args.min_size,
        max_size=args.max_size,
    )
    crawler = _make_crawler(args)
    results = crawler.find(filters, write_to=args.write_to)
    output = run_steps(crawler, results, args.steps, _step_settings(args))
    if not args.quiet:
        _print_lines(output)


def _run_stats(args: argparse.Namespace) -> None:
    summary = _make_crawler(args).stats()
    if args.json:
        print(json.dumps(summary.to_dict(), indent=2))
        return

    print(f"Root: {summary.root}")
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


def _run_clean_cache(args: argparse.Namespace) -> None:
    _make_crawler(args).clear_cache(dry_run=args.dry_run)


def _run_dedupe(args: argparse.Namespace) -> None:
    groups = _make_crawler(args).find_duplicates(
        args.by, remove=args.remove, keep=args.keep, dry_run=args.dry_run
    )
    for group in groups:
        size = human_size(group.size) if group.size is not None else "n/a"
        print(f"--- duplicate group ({group.key[:12]}, size={size}) ---")
        for path in group.files:
            print(f"  {path}")


def _run_remove_empty_dirs(args: argparse.Namespace) -> None:
    _make_crawler(args).remove_empty_dirs(dry_run=args.dry_run)


def _run_move(args: argparse.Namespace) -> None:
    paths = _required_input(args.files)
    first_step = Step("move", (args.destination,))
    _print_lines(_run_chain(args, paths, first_step))


def _run_copy(args: argparse.Namespace) -> None:
    paths = _required_input(args.files)
    first_step = Step("copy", (args.destination,))
    _print_lines(_run_chain(args, paths, first_step))


def _run_remove(args: argparse.Namespace) -> None:
    paths = _required_input(args.files)
    _print_lines(_run_chain(args, paths, Step("remove")))


def _run_rename(args: argparse.Namespace) -> None:
    paths = _required_input(args.files)
    first_step = Step("rename", (args.pattern, args.replacement))
    _print_lines(_run_chain(args, paths, first_step))


def _run_rename_case(args: argparse.Namespace) -> None:
    paths = _required_input(args.files)
    first_step = Step("rename-case", (args.case,))
    _print_lines(_run_chain(args, paths, first_step))


def _run_compress(args: argparse.Namespace) -> None:
    paths = read_input_paths(args.sources)
    if paths is None:
        paths = [args.root or "."]
    first_step = Step("compress", (args.archive,))
    _print_lines(_run_chain(args, paths, first_step))


def _run_extract(args: argparse.Namespace) -> None:
    extracted = extract(
        args.archive,
        args.destination,
        overwrite=args.overwrite,
        show_progress=_should_show_progress(args),
        limits=NO_EXTRACTION_LIMITS if args.no_limits else None,
    )
    _print_lines(_run_chain(args, extracted, None))


def _run_strip(args: argparse.Namespace) -> None:
    paths = read_input_paths(args.files)
    if paths == []:
        logging.getLogger(__name__).info("No paths were piped in, nothing to strip")
        return

    options = StripOptions(
        strip_comments=not args.no_comments,
        strip_docstrings=not args.no_docstrings,
        run_isort=not args.no_isort,
        run_black=not args.no_black,
    )
    changed = _make_crawler(args).strip_comments_and_docstrings(
        paths,
        options=options,
        backup_suffix=None if args.no_backup else ".bak",
        dry_run=args.dry_run,
    )
    _print_lines(changed)


def _run_join(args: argparse.Namespace) -> None:
    extra_files = args.extra_file or DEFAULT_BUNDLE_EXTRA_FILES
    _make_crawler(args).join_package(
        args.output_file,
        include_extensions=args.ext,
        extra_files=extra_files,
        exclude_dirs=args.exclude_dir or (),
    )


def _run_split(args: argparse.Namespace) -> None:
    _print_lines(
        split_bundle(args.bundle_file, args.output_dir, overwrite=args.overwrite)
    )


def _wrap(text: str) -> str:
    return textwrap.fill(text, width=_HELP_WIDTH)


def _add_dry_run(command: argparse.ArgumentParser) -> None:
    command.add_argument(
        "--dry-run",
        action="store_true",
        help="only log what would change, change nothing",
    )


def _add_overwrite(command: argparse.ArgumentParser) -> None:
    command.add_argument(
        "--overwrite",
        action="store_true",
        help=(
            "replace existing files and archives (default: skip existing files, "
            "stop at an existing archive)"
        ),
    )


def _add_unique_names(command: argparse.ArgumentParser) -> None:
    command.add_argument(
        "--unique-names",
        action="store_true",
        help=(
            "when moving or copying, give a file whose name is taken the first "
            "free numbered name (mail.pst -> mail-01.pst) instead of skipping it; "
            "not with --overwrite"
        ),
    )


def _add_chain_options(command: argparse.ArgumentParser) -> None:
    _add_unique_names(command)
    group = command.add_argument_group("chain steps", _wrap(_CHAIN_HELP))
    group.add_argument(
        "--move-to",
        dest="steps",
        action=AppendStep,
        const="move",
        metavar="DIR",
        help="move the paths into DIR",
    )
    group.add_argument(
        "--copy-to",
        dest="steps",
        action=AppendStep,
        const="copy",
        metavar="DIR",
        help="copy the paths into DIR; the next step gets the copies",
    )
    group.add_argument(
        "--rename",
        dest="steps",
        action=AppendStep,
        const="rename",
        nargs=2,
        metavar=("PATTERN", "REPLACEMENT"),
        help="replace PATTERN with REPLACEMENT in the file names",
    )
    group.add_argument(
        "--rename-case",
        dest="steps",
        action=AppendStep,
        const="rename-case",
        choices=NAME_CASE_CHOICES,
        help="rename the files to this naming style",
    )
    group.add_argument(
        "--compress",
        dest="steps",
        action=AppendStep,
        const="compress",
        metavar="ARCHIVE",
        help="put the paths into ARCHIVE (.zip, .tar.gz, .tgz or .gz)",
    )
    group.add_argument(
        "--remove",
        dest="steps",
        action=AppendStep,
        const="remove",
        nargs=0,
        help="permanently delete the paths; must be the last step",
    )
    command.set_defaults(steps=())


def _add_tree_command(commands: _Commands) -> None:
    command_help = _CommandHelp(
        summary="Print the directory tree of the root",
        details="Directories come first, and hidden entries are shown.",
        examples=(
            "crawler tree",
            "crawler tree --root ~/Projects --max-depth 2 --show-size",
            "crawler tree --hide-hidden --quiet --to-file tree.md",
        ),
    )
    command = commands.add("tree", _run_tree, command_help)
    command.add_argument(
        "--max-depth", type=int, metavar="N", help="show N levels (default: all)"
    )
    command.add_argument(
        "--hide-hidden", action="store_true", help="leave out names starting with '.'"
    )
    command.add_argument(
        "--show-size", action="store_true", help="show the size of each file"
    )
    command.add_argument(
        "--to-file", metavar="FILE", help="also write the tree to this Markdown file"
    )
    command.add_argument(
        "--quiet", action="store_true", help="do not print the tree to the console"
    )


def _add_find_command(commands: _Commands) -> None:
    command_help = _CommandHelp(
        summary="List files, optionally filtered, and act on them",
        details=(
            "Without filters every file is listed. Each filter you add must match. "
            "The paths go to standard output, ready for a pipe, or to the chain "
            "steps below."
        ),
        examples=(
            "crawler find --root ~/Downloads",
            "crawler find --ext py md --name test",
            'crawler find --root D:/Backups --glob "old/Temp/**"',
            'crawler find --root D:/Backups --glob "**/temp/*.log" --ignore-case',
            'crawler find --regex "/old/Temp/" -i',
            "crawler find --category images --modified-after 2024-01-01",
            "crawler find --min-size 10000000 --sort-by size --sort-order desc",
            "crawler find --ext log --root D:/ --remove --dry-run",
            'crawler find --regex "invoice_.*\\.docx$" --compress invoices.zip \\',
            "    --move-to F:/archive",
            "crawler find --ext pst ost --move-to E:/Mail --unique-names",
            "crawler find --ext pst ost --copy-to E:/Mail --unique-names",
            "crawler find --ext tmp | crawler remove",
        ),
    )
    command = commands.add("find", _run_find, command_help)
    filters = command.add_argument_group("filters (all optional)")
    filters.add_argument("--name", metavar="TEXT", help="part of the file name")
    filters.add_argument(
        "--ext", nargs="+", metavar="EXT", help="extensions; the dot is optional"
    )
    filters.add_argument("--category", choices=CATEGORIES, help="file category")
    filters.add_argument(
        "--glob",
        metavar="PATTERN",
        help=(
            "file name pattern, such as 'IMG_*.jpg'; with a /, a pattern for the"
            " end of the path, such as 'old/Temp/**' (** crosses directories)"
        ),
    )
    filters.add_argument(
        "--regex",
        metavar="PATTERN",
        help="regular expression searched in the full path, written with /",
    )
    filters.add_argument(
        "-i",
        "--ignore-case",
        action="store_true",
        help="match --glob and --regex without regard to case",
    )
    filters.add_argument(
        "--modified-after", metavar="DATE", help="modified on or after YYYY-MM-DD"
    )
    filters.add_argument(
        "--modified-before", metavar="DATE", help="modified on or before YYYY-MM-DD"
    )
    filters.add_argument("--min-size", type=int, metavar="BYTES", help="minimum size")
    filters.add_argument("--max-size", type=int, metavar="BYTES", help="maximum size")
    command.add_argument(
        "--write-to", metavar="FILE", help="also write the matches, one per line"
    )
    command.add_argument("--quiet", action="store_true", help="print nothing")
    _add_overwrite(command)
    _add_dry_run(command)
    _add_chain_options(command)


def _add_stats_command(commands: _Commands) -> None:
    command_help = _CommandHelp(
        summary="Print the file count and sizes by category and extension",
        details="Use --ignore-dir to leave directories out.",
        examples=(
            "crawler stats --root ~/Downloads",
            "crawler stats --ignore-dir .venv --json",
        ),
    )
    command = commands.add("stats", _run_stats, command_help)
    command.add_argument("--json", action="store_true", help="print JSON instead")


def _add_cleanup_commands(commands: _Commands) -> None:
    cache_names = ", ".join(DEFAULT_CACHE_DIR_PATTERNS + DEFAULT_CACHE_FILE_PATTERNS)
    clean_help = _CommandHelp(
        summary="Remove cache directories and junk files",
        details=(
            f"That means {cache_names}. It never enters .git, site-packages or Python "
            "environments (directories with pyvenv.cfg or conda-meta), so virtual "
            "environments keep working."
        ),
        examples=(
            "crawler clean-cache --dry-run",
            "crawler clean-cache --root ~/Projects",
        ),
    )
    clean_cache = commands.add("clean-cache", _run_clean_cache, clean_help)
    _add_dry_run(clean_cache)

    dedupe_help = _CommandHelp(
        summary="List duplicate files and optionally remove them",
        details=(
            "Files in .git or Python environments are never removed. The survivor "
            "of each group is its first or last file in the --sort-by order."
        ),
        examples=(
            "crawler dedupe --root ~/Pictures",
            "crawler dedupe --by name",
            "crawler dedupe --remove --keep first --dry-run",
            "crawler dedupe --remove --keep last --sort-by date",
        ),
    )
    dedupe = commands.add("dedupe", _run_dedupe, dedupe_help)
    dedupe.add_argument(
        "--by",
        choices=["content", "name"],
        default="content",
        help="compare file content or only file names (default: %(default)s)",
    )
    dedupe.add_argument(
        "--remove", action="store_true", help="delete all but one file per group"
    )
    dedupe.add_argument(
        "--keep",
        choices=["first", "last"],
        default="first",
        help="which file of a group survives --remove (default: %(default)s)",
    )
    _add_dry_run(dedupe)

    empty_help = _CommandHelp(
        summary="Remove empty directories, deepest first",
        details="Directories inside .git or Python environments are left alone.",
        examples=("crawler remove-empty-dirs --dry-run",),
    )
    empty_dirs = commands.add("remove-empty-dirs", _run_remove_empty_dirs, empty_help)
    _add_dry_run(empty_dirs)


def _add_file_commands(commands: _Commands) -> None:
    _add_move_command(commands)
    _add_copy_command(commands)
    _add_remove_command(commands)
    _add_rename_command(commands)
    _add_rename_case_command(commands)


def _add_move_command(commands: _Commands) -> None:
    command_help = _CommandHelp(
        summary="Move files into a directory",
        details=(
            "The directory is created when missing. Without FILE, the paths are "
            "read from standard input. Prints the new paths. A file whose name is "
            "taken is skipped, replaced with --overwrite, or moved under a "
            "numbered name with --unique-names."
        ),
        examples=(
            "crawler move a.txt b.txt --to ~/Sorted",
            "crawler move IMG_001.jpg --to ~/Pictures --overwrite --dry-run",
            "crawler move a/mail.pst b/mail.pst --to E:/Mail --unique-names",
            "crawler find --ext pst ost --root E:/ --move-to E:/Mail --unique-names",
            "crawler find --category video | crawler move --to ~/Videos",
        ),
    )
    command = commands.add("move", _run_move, command_help)
    command.add_argument("files", nargs="*", metavar="FILE", help="files to move")
    command.add_argument(
        "--to",
        required=True,
        dest="destination",
        metavar="DIR",
        help="target directory",
    )
    _add_overwrite(command)
    _add_dry_run(command)
    _add_chain_options(command)


def _add_copy_command(commands: _Commands) -> None:
    command_help = _CommandHelp(
        summary="Copy files into a directory",
        details=(
            "The directory is created when missing, and copies keep their "
            "modification times. Each copy is written under a temporary name and "
            "renamed once complete. Without FILE, the paths are read from standard "
            "input. Prints the paths of the copies. A file whose name is taken is "
            "skipped, replaced with --overwrite, or copied under a numbered name "
            "with --unique-names."
        ),
        examples=(
            "crawler copy a.txt b.txt --to ~/Backup",
            "crawler copy report.docx --to ~/Shared --overwrite --dry-run",
            "crawler copy a/mail.pst b/mail.pst --to E:/Mail --unique-names",
            "crawler find --ext pst ost --root E:/ --copy-to E:/Mail --unique-names",
            "crawler find --category images | crawler copy --to F:/photos",
        ),
    )
    command = commands.add("copy", _run_copy, command_help)
    command.add_argument("files", nargs="*", metavar="FILE", help="files to copy")
    command.add_argument(
        "--to",
        required=True,
        dest="destination",
        metavar="DIR",
        help="target directory",
    )
    _add_overwrite(command)
    _add_dry_run(command)
    _add_chain_options(command)


def _add_remove_command(commands: _Commands) -> None:
    command_help = _CommandHelp(
        summary="Permanently delete files or directories",
        details=(
            "Nothing goes to the trash, so try --dry-run first. Without PATH, the "
            "paths are read from standard input. Prints the removed paths."
        ),
        examples=(
            "crawler remove old.zip build --dry-run",
            "crawler find --ext log --root D:/ | crawler remove",
        ),
    )
    command = commands.add("remove", _run_remove, command_help)
    command.add_argument("files", nargs="*", metavar="PATH", help="paths to delete")
    _add_dry_run(command)
    command.set_defaults(steps=())


def _add_rename_command(commands: _Commands) -> None:
    command_help = _CommandHelp(
        summary="Rename files by replacing text in their names",
        details=(
            "PATTERN and REPLACEMENT come first, then the files. Without FILE, the "
            "paths are read from standard input. A file is skipped when the new "
            "name already exists. Prints the paths after renaming."
        ),
        examples=(
            "crawler rename IMG_ photo_ IMG_001.jpg IMG_002.jpg",
            'crawler rename "\\s+" _ "my file.txt" --regex --dry-run',
            "crawler find --name IMG_ | crawler rename IMG_ photo_",
        ),
    )
    command = commands.add("rename", _run_rename, command_help)
    command.add_argument("pattern", metavar="PATTERN", help="text to replace")
    command.add_argument("replacement", metavar="REPLACEMENT", help="new text")
    command.add_argument("files", nargs="*", metavar="FILE", help="files to rename")
    command.add_argument(
        "--regex",
        action="store_true",
        dest="rename_regex",
        help="treat PATTERN as a regular expression, also in --rename steps",
    )
    _add_overwrite(command)
    _add_dry_run(command)
    _add_chain_options(command)


def _add_rename_case_command(commands: _Commands) -> None:
    command_help = _CommandHelp(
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
    command = commands.add("rename-case", _run_rename_case, command_help)
    command.add_argument("files", nargs="*", metavar="FILE", help="files to rename")
    command.add_argument(
        "--to",
        required=True,
        choices=NAME_CASE_CHOICES,
        dest="case",
        help="the new naming style",
    )
    _add_overwrite(command)
    _add_dry_run(command)
    _add_chain_options(command)


def _add_python_commands(commands: _Commands) -> None:
    strip_help = _CommandHelp(
        summary="Strip comments and docstrings from Python files",
        details=(
            "Afterward imports are sorted with isort and code is formatted with "
            "Black. A .bak copy of each changed file is kept. Without FILE, piped "
            "paths are used, or else every .py file below the root outside .git and "
            "environments. Prints the changed files."
        ),
        examples=(
            "crawler strip --dry-run",
            "crawler strip app/main.py --no-docstrings --no-backup",
            "crawler find --ext py --name _test | crawler strip --no-black",
        ),
    )
    strip = commands.add("strip", _run_strip, strip_help)
    strip.add_argument("files", nargs="*", metavar="FILE", help="files to strip")
    strip.add_argument("--no-comments", action="store_true", help="keep comments")
    strip.add_argument("--no-docstrings", action="store_true", help="keep docstrings")
    strip.add_argument("--no-isort", action="store_true", help="do not sort imports")
    strip.add_argument("--no-black", action="store_true", help="do not run Black")
    strip.add_argument("--no-backup", action="store_true", help="write no .bak files")
    _add_dry_run(strip)

    join_help = _CommandHelp(
        summary="Bundle the text files below the root into one file",
        details=(
            "Binary files, .git and Python environments are left out. "
            '"crawler split" rebuilds the files.'
        ),
        examples=(
            "crawler join bundle.txt",
            "crawler join bundle.txt --ext .py .toml --exclude-dir tests",
        ),
    )
    join = commands.add("join", _run_join, join_help)
    join.add_argument("output_file", metavar="BUNDLE", help="file to write")
    join.add_argument(
        "--ext",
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
    join.add_argument(
        "--exclude-dir",
        action="append",
        metavar="NAME",
        help="leave out directories with this name; repeat for more",
    )

    split_help = _CommandHelp(
        summary="Rebuild the files of a bundle made by join",
        details=(
            "Paths that would leave the output directory are refused. Prints the "
            "restored paths."
        ),
        examples=("crawler split bundle.txt --out restored",),
    )
    split = commands.add("split", _run_split, split_help)
    split.add_argument("bundle_file", metavar="BUNDLE", help="bundle to read")
    split.add_argument(
        "--out",
        required=True,
        dest="output_dir",
        metavar="DIR",
        help="directory to write the files to",
    )
    _add_overwrite(split)


def _add_archive_commands(commands: _Commands) -> None:
    compress_help = _CommandHelp(
        summary="Create a .zip, .tar.gz (.tgz) or .gz file",
        details=(
            "ARCHIVE comes first, then the files and directories to put in it; "
            "without SOURCE, piped paths are used, or else the root. The extension "
            "of ARCHIVE picks the format, and a .gz file holds one file. Names in "
            "the archive are relative to --root when given, or else to the folder "
            "that holds all sources. Prints the archive path."
        ),
        examples=(
            "crawler compress src.tar.gz src tests",
            "crawler compress backup.zip report.pdf photos",
            "crawler compress server.log.gz server.log",
            "crawler compress app.zip --root ~/Projects/app",
            "crawler find --ext docx | crawler compress docs.zip --move-to F:/archive",
        ),
    )
    compress_command = commands.add("compress", _run_compress, compress_help)
    compress_command.add_argument(
        "archive", metavar="ARCHIVE", help="archive to create"
    )
    compress_command.add_argument(
        "sources",
        nargs="*",
        metavar="SOURCE",
        help="files and directories to add",
    )
    _add_overwrite(compress_command)
    _add_dry_run(compress_command)
    _add_chain_options(compress_command)

    extract_help = _CommandHelp(
        summary="Extract a .zip, .tar.gz (.tgz) or .gz file",
        details=(
            "Members that would land outside the target directory are refused, and "
            "links are skipped. Extraction stops past 16 GiB, 100,000 members or a "
            "200 to 1 compression ratio, which catches zip bombs; --no-limits lifts "
            "these limits. Prints the extracted files."
        ),
        examples=(
            "crawler extract src.tar.gz --to restored",
            "crawler extract backup.zip",
            "crawler extract server.log.gz",
            "crawler extract photos.zip --to tmp --rename-case snake",
            "crawler extract disk-image.tar.gz --to E:/restore --no-limits",
        ),
    )
    extract_command = commands.add("extract", _run_extract, extract_help)
    extract_command.add_argument("archive", metavar="ARCHIVE", help="file to extract")
    extract_command.add_argument(
        "--to",
        dest="destination",
        metavar="DIR",
        help="target directory (default: next to ARCHIVE)",
    )
    extract_command.add_argument(
        "--no-limits",
        action="store_true",
        help="extract archives of any size and compression ratio (default: stop at"
        " 16 GiB, 100,000 members or a 200 to 1 ratio)",
    )
    _add_overwrite(extract_command)
    _add_chain_options(extract_command)
