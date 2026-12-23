"""Helpers that the crawler is built on and that other programs can use too.

`iter_paths` walks a tree lazily, `atomic_path` writes files that are never left half
done, `hash_file` compares contents, `categorize` sorts names into categories, and
`ProgressMeter` shows how far a long operation is.
"""

from __future__ import annotations

from crawler._atomic import atomic_path
from crawler._categories import CATEGORIES
from crawler._categories import FILE_CATEGORIES
from crawler._categories import categorize
from crawler._formatting import human_size
from crawler._formatting import parse_size
from crawler._hashing import HEAD_HASH_BYTES
from crawler._hashing import hash_file
from crawler._progress import ProgressMeter
from crawler._scanning import iter_paths
from crawler._scanning import normalize_path

__all__ = [
    "CATEGORIES",
    "FILE_CATEGORIES",
    "HEAD_HASH_BYTES",
    "ProgressMeter",
    "atomic_path",
    "categorize",
    "hash_file",
    "human_size",
    "iter_paths",
    "normalize_path",
    "parse_size",
]
