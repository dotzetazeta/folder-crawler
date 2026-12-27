"""The command line: `crawler` or `python -m crawler`. Start with `app`.

- `app`: builds the parser, runs the chosen command and shows errors
- `options`: what the commands share: global options, help texts and common switches
- `find_command`: `find`
- `file_commands`: `move`, `copy`, `rename`, `rename-case`, `remove` and `undo`
- `folder_commands`: `tree`, `stats` and `compare`
- `cleanup_commands`: `dedupe`, `clean-cache` and `remove-empty-dirs`
- `archive_commands`: `compress` and `extract`
- `python_commands`: `strip`, `join` and `split`
- `chain`: several steps in one call, each with the files of the step before
- `journal`: remembers moves and renames for `undo`
"""

from __future__ import annotations

from crawler._cli.app import build_parser
from crawler._cli.app import main

__all__ = ["build_parser", "main"]
