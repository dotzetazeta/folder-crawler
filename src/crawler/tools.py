"""Helpers that the crawler is built on and that other programs can use too.

`iter_paths` walks a tree lazily, `atomic_path` writes files that are never left half
done, `hash_file` compares contents, `categorize` sorts names into categories, and
`ProgressMeter` shows how far a long operation is.
"""

from __future__ import annotations

from crawler._common.atomic import atomic_path
from crawler._common.categories import CATEGORIES
from crawler._common.categories import FILE_CATEGORIES
from crawler._common.categories import categorize
from crawler._common.paths import normalize_path
from crawler._common.progress import ProgressMeter
from crawler._common.sizes import human_size
from crawler._common.sizes import parse_size
from crawler._compare.hashing import HEAD_HASH_BYTES
from crawler._compare.hashing import hash_file
from crawler._scan.walk import iter_paths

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
