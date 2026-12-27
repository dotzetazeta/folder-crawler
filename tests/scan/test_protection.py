from __future__ import annotations

from pathlib import Path

from crawler._scan.protection import ProtectedPaths
from crawler._scan.protection import is_environment_dir


def test_is_environment_dir_detects_pyvenv_cfg(sample_tree: Path) -> None:
    assert is_environment_dir((sample_tree / ".venv").as_posix())
    assert not is_environment_dir(sample_tree.as_posix())


def test_is_environment_dir_detects_conda_meta(tmp_path: Path) -> None:
    (tmp_path / "conda-meta").mkdir()

    assert is_environment_dir(tmp_path.as_posix())


def test_protected_paths_cover_files_inside_environments(sample_tree: Path) -> None:
    protected = ProtectedPaths()
    inside = sample_tree / ".venv" / "Lib" / "site-packages" / "pkg" / "data.txt"

    assert protected.contains_file(inside.as_posix())
    assert not protected.contains_file((sample_tree / "a.txt").as_posix())


def test_protected_paths_cover_version_control_data(sample_tree: Path) -> None:
    head = sample_tree / ".git" / "HEAD"

    assert ProtectedPaths().contains_file(head.as_posix())


def test_protected_paths_cover_site_packages_without_environment(
    tmp_path: Path,
) -> None:
    module = tmp_path / "Lib" / "site-packages" / "pkg" / "mod.py"

    assert ProtectedPaths().contains_file(module.as_posix())
