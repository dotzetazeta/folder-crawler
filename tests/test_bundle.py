from __future__ import annotations

from pathlib import Path

import pytest

from crawler import BundleFormatError
from crawler import UnsafePathError
from crawler import iter_bundled_files
from crawler import join_files
from crawler import split_bundle


def test_join_files_skips_binary_files(tmp_path: Path) -> None:
    (tmp_path / "text.txt").write_text("text", encoding="utf-8")
    (tmp_path / "blob.bin").write_bytes(b"\xff\xfe\x00")
    paths = [(tmp_path / name).as_posix() for name in ("blob.bin", "text.txt")]

    joined = join_files(tmp_path.as_posix(), paths, tmp_path / "bundle.txt")

    assert joined == 1
    assert list(iter_bundled_files(tmp_path / "bundle.txt")) == [("text.txt", "text")]


def test_iter_bundled_files_rejects_missing_end_marker(tmp_path: Path) -> None:
    bundle = tmp_path / "bundle.txt"
    bundle.write_text("# ===== BEGIN FILE: a.txt =====\ntext\n", encoding="utf-8")

    with pytest.raises(BundleFormatError):
        list(iter_bundled_files(bundle))


def test_split_bundle_rejects_paths_outside_the_destination(tmp_path: Path) -> None:
    bundle = tmp_path / "bundle.txt"
    bundle.write_text(
        "# ===== BEGIN FILE: ../escaped.txt =====\nx\n"
        "# ===== END FILE: ../escaped.txt =====\n",
        encoding="utf-8",
    )

    with pytest.raises(UnsafePathError):
        split_bundle(bundle, tmp_path / "out")
    assert not (tmp_path / "escaped.txt").exists()
