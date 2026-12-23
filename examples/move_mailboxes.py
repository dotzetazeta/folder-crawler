"""Move (or copy) every Outlook data file (.pst and .ost) below a folder into one.

No file is ever skipped or overwritten: with `if_exists="rename"`, a file whose name is
taken in the destination gets the first free number, so `mail.pst` becomes
`mail-01.pst`, then `mail-02.pst`, and so on. Names are compared without regard to case,
as Windows does.

Usage::

    python examples/move_mailboxes.py SOURCE DESTINATION --dry-run
    python examples/move_mailboxes.py SOURCE DESTINATION
    python examples/move_mailboxes.py SOURCE DESTINATION --copy

Run with `--dry-run` first: it prints every planned move and changes nothing.
The same is possible without this script::

    crawler find --root SOURCE --ext pst ost --move-to DESTINATION --if-exists rename
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from crawler import Crawler
from crawler import IncompleteError


def find_mailboxes(crawler: Crawler, destination: Path) -> list[str]:
    """Return the .pst and .ost files, leaving out those already in `destination`."""
    mailboxes: list[str] = []
    for path in crawler.find(extensions=["pst", "ost"]):
        if not Path(path).is_relative_to(destination):
            mailboxes.append(path)
    return mailboxes


def main(argv: list[str] | None = None) -> int:
    """Run the script and return its exit status."""
    parser = argparse.ArgumentParser(
        description=(
            "Move or copy every .pst and .ost file below SOURCE into DESTINATION. "
            "Clashing names get a number (mail-01.pst); nothing is overwritten."
        )
    )
    parser.add_argument("source", type=Path, help="folder to search, recursively")
    parser.add_argument(
        "destination", type=Path, help="folder to move into (created when missing)"
    )
    parser.add_argument(
        "--copy", action="store_true", help="copy the files, leave the originals"
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="show the planned moves, change nothing"
    )
    args = parser.parse_args(argv)
    if not args.source.is_dir():
        parser.error(f"source is not a folder: {args.source}")

    crawler = Crawler(args.source)
    destination = args.destination.expanduser().resolve()
    transfer = crawler.copy if args.copy else crawler.move
    failed: dict[str, str] = {}
    try:
        done = transfer(
            find_mailboxes(crawler, destination),
            destination,
            if_exists="rename",
            dry_run=args.dry_run,
        )
    except IncompleteError as error:
        done, failed = error.done, error.failed
    for old_path, new_path in done.items():
        print(f"{old_path} -> {new_path}")
    for path, reason in failed.items():
        # Outlook keeps its files open while it runs.
        print(f"failed: {path} ({reason})", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
