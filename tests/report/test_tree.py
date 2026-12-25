from __future__ import annotations

import logging
import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

from conftest import write_files
from crawler._report.tree import TreeRenderer
from crawler._scan.walk import ScanOptions


def test_tree_lists_directories_before_files(tmp_path: Path) -> None:
    write_files(tmp_path, {"b.txt": "", "a/inner.txt": "", ".dot": ""})

    lines = TreeRenderer(root=tmp_path.as_posix()).render()

    assert lines == [
        f"{tmp_path.name}/",
        "├── a/",
        "│   └── inner.txt",
        "├── .dot",
        "└── b.txt",
    ]


def test_tree_can_hide_hidden_entries_and_ignored_dirs(tmp_path: Path) -> None:
    write_files(tmp_path, {"keep.txt": "", ".dot": "", "skip/x.txt": ""})

    renderer = TreeRenderer(
        root=tmp_path.as_posix(),
        options=ScanOptions(ignore_dirs={"skip"}),
        show_hidden=False,
    )

    assert renderer.render()[1:] == ["└── keep.txt"]


def test_tree_respects_max_depth(tmp_path: Path) -> None:
    write_files(tmp_path, {"a/b/c.txt": ""})

    lines = TreeRenderer(root=tmp_path.as_posix(), max_depth=1).render()

    assert lines[1:] == ["└── a/"]


def test_tree_skips_a_directory_it_cannot_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    write_files(tmp_path, {"open/a.txt": "", "locked/b.txt": ""})
    real_scandir = os.scandir

    def scandir(path: str) -> object:
        if Path(path).name == "locked":
            raise PermissionError("access denied")
        return real_scandir(path)

    monkeypatch.setattr(os, "scandir", scandir)
    with caplog.at_level(logging.WARNING):
        lines = TreeRenderer(root=tmp_path.as_posix()).render()

    assert lines[1:] == ["├── locked/", "└── open/", "    └── a.txt"]
    assert "Cannot read directory" in caplog.text


class _UnreadableEntry:
    """A directory entry whose size cannot be read, as for a file being deleted."""

    def __init__(self, entry: os.DirEntry[str]) -> None:
        self.name = entry.name
        self.path = entry.path
        self._entry = entry

    def is_dir(self, *, follow_symlinks: bool = True) -> bool:
        return self._entry.is_dir(follow_symlinks=follow_symlinks)

    def stat(self, *, follow_symlinks: bool = True) -> os.stat_result:
        raise PermissionError("access denied")


def test_tree_shows_unreadable_for_a_size_it_cannot_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_files(tmp_path, {"a.txt": "x"})
    real_scandir = os.scandir

    @contextmanager
    def scandir(path: str) -> Iterator[list[_UnreadableEntry]]:
        with real_scandir(path) as entries:
            yield [_UnreadableEntry(entry) for entry in entries]

    monkeypatch.setattr(os, "scandir", scandir)
    renderer = TreeRenderer(root=tmp_path.as_posix(), show_size=True)

    assert renderer.render()[1] == "└── a.txt  (unreadable)"
