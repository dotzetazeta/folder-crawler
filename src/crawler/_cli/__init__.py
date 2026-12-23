"""The command line interface, one module per group of commands."""

from __future__ import annotations

from crawler._cli.app import build_parser
from crawler._cli.app import main

__all__ = ["build_parser", "main"]
