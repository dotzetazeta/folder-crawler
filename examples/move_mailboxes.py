"""Move (or copy) every Outlook data file (.pst and .ost) below a folder into one.

No file is ever skipped or overwritten: `Crawler.move(..., unique_names=True)`
gives a file whose name is taken in the destination the first free numbered
name, so `mail.pst` becomes `mail-01.pst`, then `mail-02.pst`, and so on. Names
are compared without regard to case, as Windows does.

Usage::

    python examples/move_mailboxes.py SOURCE DESTINATION --dry-run
    python examples/move_mailboxes.py SOURCE DESTINATION
    python examples/move_mailboxes.py SOURCE DESTINATION --copy

Run with `--dry-run` first: it prints every planned move and changes nothing.
`--copy` leaves the originals in place and copies them, with the same naming.
The same is possible without this script::

    crawler find --root SOURCE --ext pst ost --move-to DESTINATION --unique-names
    crawler find --root SOURCE --ext pst ost --copy-to DESTINATION --unique-names
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from crawler import Crawler
from crawler import FileFilter
from crawler import normalize_path

MAILBOX_EXTENSIONS = (".pst", ".ost")


def find_mailboxes(crawler: Crawler, destination: Path) -> list[str]:
    """Return the .pst and .ost files the crawler finds, leaving out `destination`."""
    found = crawler.find(FileFilter(extensions=MAILBOX_EXTENSIONS))

    # Files already in the destination stay put when it lies inside the source.
    destination_prefix = f"{normalize_path(destination).rstrip('/')}/".casefold()
    mailboxes: list[str] = []
    for path in found:
        if path.casefold().startswith(destination_prefix):
            continue
        mailboxes.append(path)
    return mailboxes


def main(argv: list[str] | None = None) -> int:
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
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    source = args.source.expanduser().resolve()
    destination = args.destination.expanduser().resolve()
    if not source.is_dir():
        parser.error(f"source is not a folder: {source}")

    crawler = Crawler(source)
    mailboxes = find_mailboxes(crawler, destination)
    if args.copy:
        moved = crawler.copy(
            mailboxes, destination, unique_names=True, dry_run=args.dry_run
        )
    else:
        moved = crawler.move(
            mailboxes, destination, unique_names=True, dry_run=args.dry_run
        )

    if args.copy:
        action, done = "copy", "copied"
    else:
        action, done = "move", "moved"
    verb = f"Would {action}" if args.dry_run else done.capitalize()
    print(f"{verb} {len(moved)} of {len(mailboxes)} file(s) into {destination}")

    failed = len(mailboxes) - len(moved)
    if failed:
        # The crawler logged each file it could not move, such as an open .ost.
        print(f"{failed} file(s) could not be {done}; see the warnings above")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
