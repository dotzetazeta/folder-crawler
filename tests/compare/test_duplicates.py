from __future__ import annotations

import logging
import os
from pathlib import Path

import pytest

from conftest import write_files
from crawler import Crawler
from crawler import DuplicateGroup
from crawler._compare.duplicates import Keep
from crawler._compare.duplicates import find_duplicate_groups
from crawler.tools import HEAD_HASH_BYTES


def test_large_files_differing_after_the_head_are_not_duplicates(
    tmp_path: Path,
) -> None:
    head = b"x" * HEAD_HASH_BYTES
    first = tmp_path / "first.bin"
    second = tmp_path / "second.bin"
    first.write_bytes(head + b"a")
    second.write_bytes(head + b"b")

    assert find_duplicate_groups([first.as_posix(), second.as_posix()]) == []


def test_empty_files_are_ignored(tmp_path: Path) -> None:
    paths = []
    for name in ("one", "two"):
        (tmp_path / name).touch()
        paths.append((tmp_path / name).as_posix())

    assert find_duplicate_groups(paths) == []


def test_grouping_by_name_ignores_case() -> None:
    groups = find_duplicate_groups(["/a/Notes.txt", "/b/notes.TXT", "/c/x"], "name")

    assert groups == [
        DuplicateGroup(
            key="notes.txt", size=None, files=["/a/Notes.txt", "/b/notes.TXT"]
        )
    ]


def test_extras_leave_out_the_chosen_survivor() -> None:
    group = DuplicateGroup(key="k", size=1, files=["/a", "/b", "/c"])

    assert group.extras("first") == ["/b", "/c"]
    assert group.extras("last") == ["/a", "/b"]


def test_find_duplicate_groups_rejects_unknown_mode() -> None:
    with pytest.raises(ValueError, match="by must be"):
        # The value is invalid on purpose.
        find_duplicate_groups([], "size")  # type: ignore[arg-type]


def test_extras_reject_an_unknown_keep() -> None:
    group = DuplicateGroup(key="k", size=1, files=["/a", "/b"])

    with pytest.raises(ValueError, match="keep must be one of"):
        group.extras("middle")  # type: ignore[arg-type]


def test_large_files_with_the_same_head_are_compared_in_full(tmp_path: Path) -> None:
    head = b"x" * HEAD_HASH_BYTES
    same = [tmp_path / "a.bin", tmp_path / "b.bin"]
    for path in same:
        path.write_bytes(head + b"tail")
    different = tmp_path / "c.bin"
    different.write_bytes(head + b"TAIL")

    groups = find_duplicate_groups([p.as_posix() for p in [*same, different]])

    assert [group.files for group in groups] == [[p.as_posix() for p in same]]


def test_unreadable_files_are_left_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    files = [tmp_path / "a.txt", tmp_path / "b.txt"]
    for path in files:
        path.write_text("same", encoding="utf-8")

    def locked(_path: str) -> str:
        raise PermissionError("access denied")

    monkeypatch.setattr("crawler._compare.duplicates.hash_file_head", locked)
    with caplog.at_level(logging.WARNING):
        groups = find_duplicate_groups([p.as_posix() for p in files])

    assert groups == []
    assert "Skipping" in caplog.text


def _copies(root: Path, ages: dict[str, int]) -> None:
    for name, modified in ages.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("same", encoding="utf-8")
        os.utime(path, (modified, modified))


def test_the_oldest_copy_stays(tmp_path: Path) -> None:
    _copies(tmp_path, {"IMG.jpg": 1000, "Copy of IMG.jpg": 2000, "b/IMG.jpg": 3000})

    removed = Crawler(tmp_path).remove_duplicates()

    assert [path.name for path in tmp_path.glob("**/*.jpg")] == ["IMG.jpg"]
    assert len(removed) == 2


@pytest.mark.parametrize(
    ("keep", "survivor"), [("newest", "c"), ("first", "a"), ("last", "c")]
)
def test_another_copy_can_stay(tmp_path: Path, keep: Keep, survivor: str) -> None:
    _copies(tmp_path, {"a": 2000, "b": 1000, "c": 3000})

    Crawler(tmp_path).remove_duplicates(keep=keep)

    assert [path.name for path in tmp_path.iterdir()] == [survivor]


def test_wasted_counts_all_copies_but_one() -> None:
    assert DuplicateGroup("k", 10, ["/a", "/b", "/c"]).wasted == 20
    assert DuplicateGroup("name", None, ["/a", "/b"]).wasted == 0


def test_protected_files_never_go_nor_cause_another_to_go(sample_tree: Path) -> None:
    data = sample_tree / ".venv/Lib/site-packages/pkg/data.txt"
    readme = sample_tree / ".venv/Lib/site-packages/pkg/extra.md"
    readme.write_text("# Readme\n", encoding="utf-8")

    Crawler(sample_tree).remove_duplicates(keep="first")

    assert data.exists()
    assert (sample_tree / "docs/readme.md").exists()
    assert (sample_tree / "a.txt").exists()
    assert not (sample_tree / "docs/copy.txt").exists()


def test_a_link_is_no_duplicate_of_its_file(tmp_path: Path) -> None:
    real = tmp_path / "z_real.txt"
    real.write_text("data", encoding="utf-8")
    try:
        (tmp_path / "a_link.txt").symlink_to(real)
        os.link(real, tmp_path / "b_hard_link.txt")
    except OSError:
        pytest.skip("this system does not let the user make links")

    assert Crawler(tmp_path).find_duplicates() == []


def test_find_copies_of_another_folder(tmp_path: Path) -> None:
    files = {
        "library/a.jpg": "1",
        "library/deep/b.jpg": "2",
        "phone/x.jpg": "2",
        "phone/again.jpg": "2",
        "phone/twice-1.jpg": "3",
        "phone/twice-2.jpg": "3",
        "phone/empty": "",
        "library/empty": "",
    }
    write_files(tmp_path, files)
    os.link(tmp_path / "library/a.jpg", tmp_path / "phone/link.jpg")

    for root in (tmp_path / "phone", tmp_path):
        copies = Crawler(root).find_copies_of(tmp_path / "library")

        assert [Path(path).name for path in copies] == ["again.jpg", "x.jpg"]
