from __future__ import annotations

from pathlib import Path

import pytest

from conftest import write_files
from crawler import BundleFormatError
from crawler import Crawler
from crawler import IncompleteError
from crawler import UnsafePathError


def _write_bundle(path: Path, text: str) -> Path:
<<<<<<< HEAD
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def _convert_to_windows(path: Path) -> None:
    """Change the line endings, as Git and some editors do on Windows."""
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))


=======
    path.write_text(text, encoding="utf-8")
    return path


>>>>>>> origin/main
def test_the_content_survives_the_round_trip(tmp_path: Path) -> None:
    contents = {
        "crlf.txt": b"a\r\nb\r\n",
        "no-end.txt": b"last line",
        "empty.txt": b"",
        "marker.txt": b"# ===== END FILE: marker.txt =====\n## ===== BEGIN FILE: x\n",
    }
    for name, content in contents.items():
        write_files(tmp_path / "in", {name: ""})
        (tmp_path / "in" / name).write_bytes(content)

    bundle = Crawler(tmp_path / "in").join(tmp_path / "bundle.txt")
    Crawler.split(bundle, tmp_path / "out")

    for name, content in contents.items():
        assert (tmp_path / "out" / name).read_bytes() == content


def test_join_leaves_out_binary_files_and_the_bundle_itself(tmp_path: Path) -> None:
    write_files(tmp_path, {"text.txt": "text", "bundle.txt": "old"})
    (tmp_path / "blob.bin").write_bytes(b"\xff\xfe\x00")

    bundle = Crawler(tmp_path).join(tmp_path / "bundle.txt")

    restored = Crawler.split(bundle, tmp_path / "out")
    assert [Path(path).name for path in restored] == ["text.txt"]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("# ===== BEGIN FILE: a.txt =====\ntext\n", "Missing END"),
        (
            "# ===== BEGIN FILE: a.txt =====\nx\n# ===== END FILE: b.txt =====\n",
            "Marker mismatch",
        ),
    ],
)
def test_split_rejects_broken_markers(tmp_path: Path, text: str, message: str) -> None:
    bundle = _write_bundle(tmp_path / "bundle.txt", text)

    with pytest.raises(BundleFormatError, match=message):
        Crawler.split(bundle, tmp_path / "out")
<<<<<<< HEAD
    _convert_to_windows(bundle)
    with pytest.raises(BundleFormatError, match=message):
        Crawler.split(bundle, tmp_path / "out")


def test_split_undoes_changed_line_endings(tmp_path: Path) -> None:
    contents = {"a.txt": b"one\ntwo\n", "b.txt": b"no end", "empty.txt": b""}
    (tmp_path / "in").mkdir()
    for name, content in contents.items():
        (tmp_path / "in" / name).write_bytes(content)
    bundle = Path(Crawler(tmp_path / "in").join(tmp_path / "bundle.txt"))
    _convert_to_windows(bundle)

    Crawler.split(bundle, tmp_path / "out")

    for name, content in contents.items():
        assert (tmp_path / "out" / name).read_bytes() == content


def test_split_refuses_a_file_that_is_no_bundle(tmp_path: Path) -> None:
    notes = _write_bundle(tmp_path / "notes.txt", "just text\n")

    with pytest.raises(BundleFormatError, match="No files"):
        Crawler.split(notes, tmp_path / "out")


=======


>>>>>>> origin/main
def test_split_rejects_paths_outside_the_destination(tmp_path: Path) -> None:
    bundle = _write_bundle(
        tmp_path / "bundle.txt",
        "# ===== BEGIN FILE: ../escaped.txt =====\nx\n"
        "# ===== END FILE: ../escaped.txt =====\n",
    )

    with pytest.raises(UnsafePathError):
        Crawler.split(bundle, tmp_path / "out")

    assert not (tmp_path / "escaped.txt").exists()


def test_split_reports_files_that_exist(tmp_path: Path) -> None:
    write_files(tmp_path, {"in/a.txt": "new", "in/b.txt": "b", "out/a.txt": "mine"})
    bundle = Crawler(tmp_path / "in").join(tmp_path / "bundle.txt")

    with pytest.raises(IncompleteError, match="exists"):
        Crawler.split(bundle, tmp_path / "out")
    assert (tmp_path / "out/b.txt").exists()
    assert (tmp_path / "out/a.txt").read_text(encoding="utf-8") == "mine"

    Crawler.split(bundle, tmp_path / "out", if_exists="overwrite")
    assert (tmp_path / "out/a.txt").read_text(encoding="utf-8") == "new"
