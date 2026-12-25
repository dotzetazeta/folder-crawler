from __future__ import annotations

import pytest

from crawler.tools import categorize
from crawler.tools import human_size


@pytest.mark.parametrize(
    ("path", "category"),
    [
        ("holiday.HEIC", "images"),
        ("backup.tar.gz", "archives"),
        ("script.py", "python"),
        ("notes.xyz", "other"),
        ("Makefile", "other"),
    ],
)
def test_categorize(path: str, category: str) -> None:
    assert categorize(path) == category


@pytest.mark.parametrize(
    ("num_bytes", "text"),
    [(0, "0.0 B"), (1536, "1.5 KB"), (5 * 1024**3, "5.0 GB")],
)
def test_human_size(num_bytes: int, text: str) -> None:
    assert human_size(num_bytes) == text
