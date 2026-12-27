"""Shared fixtures: a small directory tree with caches, an environment and a repo."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Iterator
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


@pytest.fixture(autouse=True)
def journal(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    """Keep the journal of `crawler undo` away from the one of the user."""
    path = tmp_path_factory.mktemp("state") / "changes.json"
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("crawler._cli.journal.journal_path", lambda: path)
        yield path


def names_in(directory: Path) -> list[str]:
    """Return the relative paths of the files below `directory`, sorted."""
    found: list[str] = []
    for path in directory.glob("**/*"):
        if path.is_file():
            found.append(path.relative_to(directory).as_posix())
    return sorted(found)


class FakeExifTool:
    """Answers like ExifTool, from a table of file name to properties.

    ExifTool is not on every machine that runs the tests. `runs` holds the lines that
    each process got on standard input.
    """

    def __init__(self) -> None:
        self.table: dict[str, dict[str, object]] = {}
        self.runs: list[list[str]] = []
        self.status = 0

    def run(
        self, _command: list[str], *, input: bytes, **_options: object
    ) -> subprocess.CompletedProcess[bytes]:
        lines = input.decode().split("\n")
        self.runs.append(lines)
        if self.status > 1:
            return subprocess.CompletedProcess([], self.status, b"", b"no perl")
        records: list[dict[str, object]] = []
        for line in lines:
            if not line.startswith("-"):
                properties = self.table.get(Path(line).name, {})
                records.append({"SourceFile": line, **properties})
        return subprocess.CompletedProcess([], 0, json.dumps(records).encode(), b"")


@pytest.fixture
def exiftool(monkeypatch: pytest.MonkeyPatch) -> FakeExifTool:
    """Replace ExifTool with a stand-in."""
    fake = FakeExifTool()
    monkeypatch.setattr(
        "crawler._find.properties.shutil.which", lambda _name: "exiftool"
    )
    monkeypatch.setattr("crawler._find.properties.subprocess.run", fake.run)
    return fake
