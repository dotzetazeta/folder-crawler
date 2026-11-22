from __future__ import annotations

from pathlib import Path

from conftest import write_files
from crawler import ScanOptions
from crawler import TreeRenderer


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
