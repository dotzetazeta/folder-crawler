"""What every change of files has in common: `if_exists`, and its result."""

from __future__ import annotations

from dataclasses import dataclass
from dataclasses import field
from typing import Literal

__all__ = ["IfExists", "Outcome"]

IfExists = Literal["error", "skip", "overwrite", "rename"]


@dataclass
class Outcome:
    """What a change did so far; it stays correct when the change is interrupted."""

    done: dict[str, str] = field(default_factory=dict)
    failed: dict[str, str] = field(default_factory=dict)
    directories: set[str] = field(default_factory=set)
