from __future__ import annotations

from pathlib import Path

from crawler import DEFAULT_CACHE_DIR_PATTERNS
from crawler import DEFAULT_CACHE_FILE_PATTERNS
from crawler import find_cache_items
from crawler._cleaning import build_name_matcher


def _find(root: Path) -> set[str]:
    items = find_cache_items(
        root.as_posix(), DEFAULT_CACHE_DIR_PATTERNS, DEFAULT_CACHE_FILE_PATTERNS
    )
    prefix = f"{root.as_posix()}/"
    return {path.removeprefix(prefix) for path in items.directories + items.files}


def test_find_cache_items_reports_project_caches(sample_tree: Path) -> None:
    assert _find(sample_tree) == {"src/__pycache__", "src/stale.pyc"}


def test_find_cache_items_never_enters_environments(sample_tree: Path) -> None:
    found = _find(sample_tree)

    assert not any(path.startswith(".venv/") for path in found)


def test_find_cache_items_reports_nothing_inside_an_environment(
    sample_tree: Path,
) -> None:
    assert _find(sample_tree / ".venv" / "Lib") == set()


def test_build_name_matcher_matches_whole_names() -> None:
    matches = build_name_matcher(["*.pyc", "__pycache__"])

    assert matches("module.pyc")
    assert matches("__pycache__")
    assert not matches("module.pyc.txt")


def test_build_name_matcher_without_patterns_matches_nothing() -> None:
    assert not build_name_matcher([])("anything")
