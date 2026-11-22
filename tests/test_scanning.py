from __future__ import annotations

from pathlib import Path

from crawler import DEFAULT_IGNORE_DIRS
from crawler import ScanOptions
from crawler import iter_paths
from crawler._scanning import is_empty_directory
from crawler._scanning import normalize_path


def _relative(paths: list[str], root: Path) -> set[str]:
    prefix = f"{root.as_posix()}/"
    return {path.removeprefix(prefix) for path in paths}


def test_iter_paths_finds_every_file_by_default(sample_tree: Path) -> None:
    found = _relative(list(iter_paths(sample_tree.as_posix())), sample_tree)

    assert ".hidden" in found
    assert "node_modules/lib.js" in found
    assert ".venv/pyvenv.cfg" in found
    assert ".git/HEAD" in found


def test_iter_paths_skips_ignored_directories(sample_tree: Path) -> None:
    options = ScanOptions(ignore_dirs=DEFAULT_IGNORE_DIRS)

    found = _relative(list(iter_paths(sample_tree.as_posix(), options)), sample_tree)

    assert "node_modules/lib.js" not in found
    assert ".venv/pyvenv.cfg" not in found
    assert "a.txt" in found


def test_iter_paths_skips_protected_directories_on_request(sample_tree: Path) -> None:
    options = ScanOptions(skip_protected=True)

    found = _relative(list(iter_paths(sample_tree.as_posix(), options)), sample_tree)

    assert not any(path.startswith((".venv/", ".git/")) for path in found)
    assert "node_modules/lib.js" in found


def test_iter_paths_stays_at_top_level_when_not_recursive(sample_tree: Path) -> None:
    options = ScanOptions(recursive=False)

    found = _relative(list(iter_paths(sample_tree.as_posix(), options)), sample_tree)

    assert found == {"a.txt", "b.py", ".hidden"}


def test_iter_paths_can_include_directories(sample_tree: Path) -> None:
    paths = iter_paths(sample_tree.as_posix(), include_dirs=True)

    assert "empty/nested" in _relative(list(paths), sample_tree)


def test_scan_options_accept_any_iterable_of_names() -> None:
    options = ScanOptions(ignore_dirs=["build", "build"])

    assert options.ignore_dirs == frozenset({"build"})


def test_normalize_path_returns_absolute_posix_path(tmp_path: Path) -> None:
    normalized = normalize_path(tmp_path / "x" / ".." / "y.txt")

    assert normalized == (tmp_path / "y.txt").as_posix()


def test_is_empty_directory_honors_ignored_entries(tmp_path: Path) -> None:
    (tmp_path / "child").mkdir()

    assert not is_empty_directory(tmp_path.as_posix())
    assert is_empty_directory(
        tmp_path.as_posix(), ignoring={(tmp_path / "child").as_posix()}
    )
