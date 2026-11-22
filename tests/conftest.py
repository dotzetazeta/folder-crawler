"""Shared fixtures: a small directory tree with caches, an environment and a repo."""

from __future__ import annotations

from pathlib import Path

import pytest

SAMPLE_FILES: dict[str, str] = {
    "a.txt": "alpha",
    "b.py": "import os\n\n\ndef main():\n    # say hi\n    return os.sep\n",
    ".hidden": "hidden",
    "docs/readme.md": "# Readme\n",
    "docs/copy.txt": "alpha",
    "src/__pycache__/module.cpython-313.pyc": "bytecode",
    "src/stale.pyc": "bytecode",
    "node_modules/lib.js": "export {}\n",
    ".venv/pyvenv.cfg": "home = /usr/bin\n",
    ".venv/Lib/site-packages/pkg/__init__.py": "",
    ".venv/Lib/site-packages/pkg/__pycache__/__init__.cpython-313.pyc": "bytecode",
    ".venv/Lib/site-packages/pkg-1.0.dist-info/METADATA": "Name: pkg\n",
    ".venv/Lib/site-packages/pkg/data.txt": "alpha",
    ".git/HEAD": "ref: refs/heads/master\n",
}

SAMPLE_EMPTY_DIRS: tuple[str, ...] = ("empty/nested", ".git/refs/heads")


def write_files(root: Path, files: dict[str, str]) -> None:
    """Create `files`, given as relative path to text content, below `root`."""
    for relative_path, content in files.items():
        path = root / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


@pytest.fixture
def sample_tree(tmp_path: Path) -> Path:
    """Return the root of a populated sample directory tree."""
    root = tmp_path / "project"
    write_files(root, SAMPLE_FILES)
    for relative_dir in SAMPLE_EMPTY_DIRS:
        (root / relative_dir).mkdir(parents=True)
    return root
