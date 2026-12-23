from __future__ import annotations

import errno
import os
import shutil
from pathlib import Path

import pytest

from conftest import names_in
from conftest import write_files
from crawler import Crawler
from crawler import IncompleteError


def _fail(*_args: object, **_kwargs: object) -> None:
    """Stand in for a file system call that fails, such as a locked file."""
    raise PermissionError("access denied")


def _put_on_another_disk(directory: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Make moving a file into `directory` fail as it does between two disks."""
    replace = os.replace

    def replace_on_one_disk(source: str, target: str) -> None:
        if not Path(source).is_relative_to(directory):
            raise OSError(errno.EXDEV, "cross-device link")
        replace(source, target)

    monkeypatch.setattr(os, "replace", replace_on_one_disk)
    monkeypatch.setattr("crawler._transfer._is_other_disk", lambda *_args: True)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_move_returns_old_and_new_paths(tmp_path: Path) -> None:
    write_files(tmp_path, {"in/a.txt": "a"})
    source, target = tmp_path / "in/a.txt", tmp_path / "out/a.txt"

    moved = Crawler(tmp_path).move([source], tmp_path / "out")

    assert moved == {source.as_posix(): target.as_posix()}
    assert names_in(tmp_path) == ["out/a.txt"]


@pytest.mark.parametrize("dry_run", [True, False])
def test_a_taken_name_stops_the_move_before_anything_changes(
    tmp_path: Path, dry_run: bool
) -> None:
    write_files(tmp_path, {"in/a.txt": "a", "in/b.txt": "b", "out/b.txt": "old"})
    crawler = Crawler(tmp_path / "in")

    with pytest.raises(FileExistsError, match="1 of 2 new names are taken"):
        crawler.move(crawler.find(), tmp_path / "out", dry_run=dry_run)

    assert names_in(tmp_path) == ["in/a.txt", "in/b.txt", "out/b.txt"]


def test_two_files_with_one_name_stop_the_move(tmp_path: Path) -> None:
    write_files(tmp_path, {"a/IMG.jpg": "1", "b/img.JPG": "2"})
    crawler = Crawler(tmp_path)

    with pytest.raises(FileExistsError):
        crawler.move(crawler.find(), tmp_path / "out")

    assert names_in(tmp_path) == ["a/IMG.jpg", "b/img.JPG"]


def test_skip_leaves_the_file_where_it_is(tmp_path: Path) -> None:
    write_files(tmp_path, {"in/a.txt": "a", "in/b.txt": "b", "out/b.txt": "old"})
    crawler = Crawler(tmp_path / "in")

    moved = crawler.move(crawler.find(), tmp_path / "out", if_exists="skip")

    assert list(moved.values()) == [(tmp_path / "out/a.txt").as_posix()]
    assert _read(tmp_path / "in/b.txt") == "b"
    assert _read(tmp_path / "out/b.txt") == "old"


def test_overwrite_replaces_the_existing_file(tmp_path: Path) -> None:
    write_files(tmp_path, {"in/a.txt": "new", "out/a.txt": "old"})

    Crawler(tmp_path).move(
        [tmp_path / "in/a.txt"], tmp_path / "out", if_exists="overwrite"
    )

    assert _read(tmp_path / "out/a.txt") == "new"


@pytest.mark.parametrize("dry_run", [True, False])
def test_overwrite_never_replaces_a_file_of_the_same_call(
    tmp_path: Path, dry_run: bool
) -> None:
    write_files(tmp_path, {"a/IMG.jpg": "1", "b/IMG.jpg": "2"})
    crawler = Crawler(tmp_path)

    with pytest.raises(IncompleteError) as caught:
        crawler.move(
            crawler.find(), tmp_path / "out", if_exists="overwrite", dry_run=dry_run
        )

    second = tmp_path / "b/IMG.jpg"
    assert list(caught.value.failed) == [second.as_posix()]
    assert _read(second) == "2"


def test_overwrite_never_replaces_a_folder(tmp_path: Path) -> None:
    write_files(tmp_path, {"in/data": "file", "out/data/kept.txt": "x"})

    with pytest.raises(IncompleteError, match="folders are not replaced"):
        Crawler(tmp_path).move(
            [tmp_path / "in/data"], tmp_path / "out", if_exists="overwrite"
        )

    assert names_in(tmp_path) == ["in/data", "out/data/kept.txt"]


def test_rename_numbers_names_that_are_taken(tmp_path: Path) -> None:
    write_files(
        tmp_path,
        {"in/a/mail.pst": "a", "in/b/Mail.pst": "b", "out/mail.pst": "old"},
    )
    crawler = Crawler(tmp_path / "in")
    files = crawler.find()

    planned = crawler.move(files, tmp_path / "out", if_exists="rename", dry_run=True)
    moved = crawler.move(files, tmp_path / "out", if_exists="rename")

    assert planned == moved
    assert names_in(tmp_path) == ["out/Mail-02.pst", "out/mail-01.pst", "out/mail.pst"]
    assert _read(tmp_path / "out/mail.pst") == "old"


def test_a_file_already_in_place_stays_as_it_is(tmp_path: Path) -> None:
    write_files(tmp_path, {"a.txt": "a"})
    path = (tmp_path / "a.txt").as_posix()

    assert Crawler(tmp_path).move([path], tmp_path) == {path: path}
    assert names_in(tmp_path) == ["a.txt"]


def test_the_other_files_go_on_after_a_failure(tmp_path: Path) -> None:
    write_files(tmp_path, {"a.txt": "a"})
    missing = tmp_path / "gone.txt"

    with pytest.raises(IncompleteError, match=r"1 path\(s\) not moved") as caught:
        Crawler(tmp_path).move([missing, tmp_path / "a.txt"], tmp_path / "out")

    assert caught.value.failed == {missing.as_posix(): "missing"}
    assert list(caught.value.done) == [(tmp_path / "a.txt").as_posix()]
    assert names_in(tmp_path) == ["out/a.txt"]


def test_a_locked_file_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_files(tmp_path, {"a.txt": "a", "b.txt": "b"})
    monkeypatch.setattr(os, "replace", _fail)

    with pytest.raises(IncompleteError, match=r"\(access denied\) and 1 more"):
        Crawler(tmp_path).move(Crawler(tmp_path).find(), tmp_path / "out")

    assert (tmp_path / "a.txt").exists()


def test_move_to_another_disk_copies_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_files(tmp_path, {"in/a.txt": "a", "in/sub/b.txt": "b"})

    _put_on_another_disk(tmp_path / "x", monkeypatch)

    Crawler(tmp_path).move([tmp_path / "in/a.txt", tmp_path / "in/sub"], tmp_path / "x")

    assert names_in(tmp_path) == ["x/a.txt", "x/sub/b.txt"]


def test_a_link_moves_to_another_disk_as_a_link(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_files(tmp_path, {"real.txt": "a"})
    try:
        (tmp_path / "link").symlink_to(tmp_path / "real.txt")
    except OSError:
        pytest.skip("this system does not let the user make links")
    _put_on_another_disk(tmp_path / "out", monkeypatch)

    Crawler(tmp_path).move([tmp_path / "link"], tmp_path / "out")

    assert (tmp_path / "out/link").is_symlink()
    assert (tmp_path / "real.txt").exists()


def test_a_failed_copy_leaves_nothing_behind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_files(tmp_path, {"in/a.txt": "a", "in/sub/b.txt": "b"})

    def copy_half(_source: str, target: str, **_options: object) -> None:
        Path(target).mkdir()
        raise OSError("disk full")

    monkeypatch.setattr(shutil, "copytree", copy_half)
    monkeypatch.setattr(shutil, "copy2", _fail)

    with pytest.raises(IncompleteError) as caught:
        Crawler(tmp_path).copy(
            [tmp_path / "in/a.txt", tmp_path / "in/sub"], tmp_path / "out"
        )

    assert set(caught.value.failed.values()) == {"access denied", "disk full"}
    assert list((tmp_path / "out").iterdir()) == []


def test_copy_keeps_the_source_and_its_date(tmp_path: Path) -> None:
    write_files(tmp_path, {"a.txt": "a"})
    os.utime(tmp_path / "a.txt", (1_600_000_000, 1_600_000_000))

    copied = Crawler(tmp_path).copy([tmp_path / "a.txt"], tmp_path / "out")

    [target] = copied.values()
    assert Path(target).stat().st_mtime == 1_600_000_000
    assert names_in(tmp_path) == ["a.txt", "out/a.txt"]


def test_copy_next_to_itself_gets_a_number(tmp_path: Path) -> None:
    write_files(tmp_path, {"a.txt": "a"})

    Crawler(tmp_path).copy([tmp_path / "a.txt"], tmp_path, if_exists="rename")

    assert names_in(tmp_path) == ["a-01.txt", "a.txt"]


def test_dry_run_changes_nothing(tmp_path: Path) -> None:
    write_files(tmp_path, {"a.txt": "a"})

    copied = Crawler(tmp_path).copy(
        [tmp_path / "a.txt"], tmp_path / "out", dry_run=True
    )

    assert list(copied.values()) == [(tmp_path / "out/a.txt").as_posix()]
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("action", ["move", "copy"])
def test_a_directory_does_not_go_into_itself(tmp_path: Path, action: str) -> None:
    write_files(tmp_path, {"a/x.txt": "x"})
    crawler = Crawler(tmp_path)

    with pytest.raises(IncompleteError, match="is inside it"):
        getattr(crawler, action)([tmp_path / "a"], tmp_path / "a" / "sub")


def test_the_list_follows_a_directory(tmp_path: Path) -> None:
    write_files(tmp_path, {"src/a.txt": "x"})
    crawler = Crawler(tmp_path)
    crawler.scan()

    crawler.copy([tmp_path / "src"], tmp_path / "copies")
    crawler.move([tmp_path / "src"], tmp_path / "moved")

    assert crawler.find() == [
        (tmp_path / "copies/src/a.txt").as_posix(),
        (tmp_path / "moved/src/a.txt").as_posix(),
    ]


def test_the_list_holds_a_replaced_file_once(tmp_path: Path) -> None:
    write_files(tmp_path, {"a/x.txt": "new", "b/x.txt": "old"})
    crawler = Crawler(tmp_path)
    crawler.scan()

    crawler.copy([tmp_path / "a/x.txt"], tmp_path / "b", if_exists="overwrite")

    assert len(crawler.find()) == 2


def test_a_root_is_never_moved_nor_removed(tmp_path: Path) -> None:
    write_files(tmp_path, {"project/a.txt": "x"})
    crawler = Crawler(tmp_path / "project")

    for path in (tmp_path / "project", tmp_path):
        with pytest.raises(ValueError, match="holds the root"):
            crawler.remove([path])
        with pytest.raises(ValueError, match="holds the root"):
            crawler.move([path], tmp_path / "other")

    assert names_in(tmp_path) == ["project/a.txt"]


# Subfolders


@pytest.mark.parametrize(
    ("pattern", "place"),
    [
        ("{category}", "documents"),
        ("{folder}", "deep/er"),
        ("{modified:%Y/%m}", "2020/09"),
        ("{modified}", "2020-09-13"),
        ("{extension}", ".txt"),
        ("by type\\{category}", "by type/documents"),
        ("{number:03}", "001"),
    ],
)
def test_subfolder_patterns(tmp_path: Path, pattern: str, place: str) -> None:
    write_files(tmp_path, {"in/deep/er/a.txt": "a"})
    path = tmp_path / "in/deep/er/a.txt"
    os.utime(path, (1_600_000_000, 1_600_000_000))

    Crawler(tmp_path / "in").move([path], tmp_path / "out", subfolder=pattern)

    assert names_in(tmp_path) == [f"out/{place}/a.txt"]


def test_folder_starts_with_the_root_when_there_are_several(tmp_path: Path) -> None:
    write_files(tmp_path, {"one/s/a.txt": "1", "two/s/a.txt": "2"})
    crawler = Crawler(tmp_path / "one", tmp_path / "two")

    crawler.copy(crawler.find(), tmp_path / "out", subfolder="{folder}")

    assert names_in(tmp_path / "out") == ["one/s/a.txt", "two/s/a.txt"]


@pytest.mark.parametrize(
    ("pattern", "message"),
    [
        ("{type}", "'category'"),
        ("{modified:%H:%M}", "colon"),
        ("{number:abc}", "Not a format for number"),
        ("{category", "Not a pattern"),
        ("{name!r}", "Not a pattern"),
        ("../{category}", "stay in the destination"),
    ],
)
def test_a_wrong_pattern_stops_before_anything_changes(
    tmp_path: Path, pattern: str, message: str
) -> None:
    write_files(tmp_path, {"a.txt": "a"})

    with pytest.raises(ValueError, match=message):
        Crawler(tmp_path).move(
            [tmp_path / "a.txt"], tmp_path / "out", subfolder=pattern
        )

    assert names_in(tmp_path) == ["a.txt"]


# Renaming


def test_rename_with_a_pattern(tmp_path: Path) -> None:
    write_files(tmp_path, {"x.PDF": "1", "y.pdf": "2"})
    for number, name in enumerate(("x.PDF", "y.pdf")):
        os.utime(tmp_path / name, (1_600_000_000 + number, 1_600_000_000 + number))
    crawler = Crawler(tmp_path, sort_by="date")

    crawler.rename(crawler.find(), "{modified:%Y-%m-%d} scan-{number:03}{extension}")

    assert names_in(tmp_path) == [
        "2020-09-13 scan-001.PDF",
        "2020-09-13 scan-002.pdf",
    ]


def test_rename_with_a_function(tmp_path: Path) -> None:
    write_files(tmp_path, {"IMG_1.jpg": "1"})
    crawler = Crawler(tmp_path)

    crawler.rename(crawler.find(), lambda name: name.replace("IMG_", "photo-"))

    assert names_in(tmp_path) == ["photo-1.jpg"]


def test_rename_reports_a_missing_file(tmp_path: Path) -> None:
    write_files(tmp_path, {"a.txt": "1"})
    files = [tmp_path / "gone.txt", tmp_path / "a.txt"]

    with pytest.raises(IncompleteError) as caught:
        Crawler(tmp_path).rename(files, "{modified:%Y}-{name}{extension}")

    assert list(caught.value.failed.values()) == ["missing"]
    assert len(caught.value.done) == 1


def test_rename_does_not_drop_the_extension(tmp_path: Path) -> None:
    write_files(tmp_path, {"a.txt": "1"})

    with pytest.raises(ValueError, match="extension"):
        Crawler(tmp_path).rename([tmp_path / "a.txt"], "scan-{number}")


@pytest.mark.parametrize("name", ["", "..", "x/y.txt", "x\\y.txt"])
def test_rename_refuses_a_name_that_is_none(tmp_path: Path, name: str) -> None:
    write_files(tmp_path, {"a": "1"})

    with pytest.raises(ValueError, match="Cannot rename"):
        Crawler(tmp_path).rename([tmp_path / "a"], lambda _name: name)

    assert names_in(tmp_path) == ["a"]


def test_rename_frees_a_name_before_it_is_taken(tmp_path: Path) -> None:
    write_files(tmp_path, {"1.txt": "one", "2.txt": "two", "3.txt": "three"})
    crawler = Crawler(tmp_path)

    crawler.rename(crawler.find(), lambda name: f"{int(name[0]) + 1}.txt")

    assert names_in(tmp_path) == ["2.txt", "3.txt", "4.txt"]
    assert _read(tmp_path / "2.txt") == "one"


def test_two_files_do_not_swap_names(tmp_path: Path) -> None:
    write_files(tmp_path, {"a.txt": "a", "b.txt": "b"})
    crawler = Crawler(tmp_path)
    swapped = {"a.txt": "b.txt", "b.txt": "a.txt"}

    with pytest.raises(FileExistsError):
        crawler.rename(crawler.find(), swapped.__getitem__)

    assert _read(tmp_path / "a.txt") == "a"


def test_rename_case_changes_only_the_stem(tmp_path: Path) -> None:
    write_files(tmp_path, {"myReport.PDF": "x", "report.txt": "y"})
    crawler = Crawler(tmp_path)

    crawler.rename_case([tmp_path / "myReport.PDF"], "snake")
    # On Windows and macOS the old and the new name are the same file.
    crawler.rename_case([tmp_path / "report.txt"], "pascal")

    assert names_in(tmp_path) == ["Report.txt", "my_report.PDF"]


# Undo


def test_undo_takes_back_the_last_move(tmp_path: Path) -> None:
    write_files(tmp_path, {"in/a.txt": "a", "in/sub/b.txt": "b"})
    crawler = Crawler(tmp_path)
    crawler.move(crawler.find(), tmp_path / "out")

    undone = crawler.undo()

    assert names_in(tmp_path) == ["in/a.txt", "in/sub/b.txt"]
    assert len(undone) == 2
    assert crawler.undo() == {}
    assert len(crawler.find()) == 2


def test_undo_takes_back_a_rename_along_a_chain(tmp_path: Path) -> None:
    write_files(tmp_path, {"1.txt": "one", "2.txt": "two"})
    crawler = Crawler(tmp_path)
    crawler.rename(crawler.find(), lambda name: f"{int(name[0]) + 1}.txt")

    crawler.undo()

    assert _read(tmp_path / "1.txt") == "one"
    assert _read(tmp_path / "2.txt") == "two"


def test_undo_reports_a_place_that_is_taken(tmp_path: Path) -> None:
    write_files(tmp_path, {"a.txt": "a", "b.txt": "b"})
    crawler = Crawler(tmp_path)
    crawler.move(crawler.find(), tmp_path / "out")
    write_files(tmp_path, {"a.txt": "new"})

    with pytest.raises(IncompleteError, match="exists"):
        crawler.undo()

    assert names_in(tmp_path) == ["a.txt", "b.txt", "out/a.txt"]
    assert _read(tmp_path / "a.txt") == "new"
    (tmp_path / "a.txt").unlink()
    assert len(crawler.undo()) == 1


def test_undo_restores_names_that_differ_only_in_case(tmp_path: Path) -> None:
    write_files(tmp_path, {"a.txt": "small", "A.txt": "large"})
    if len(names_in(tmp_path)) == 1:
        pytest.skip("both names are one file on this system")
    crawler = Crawler(tmp_path)
    crawler.rename(crawler.find(), "{number}{extension}")

    crawler.undo()

    assert names_in(tmp_path) == ["A.txt", "a.txt"]
    assert _read(tmp_path / "A.txt") == "large"


def test_undo_dry_run(tmp_path: Path) -> None:
    write_files(tmp_path, {"a.txt": "a"})
    crawler = Crawler(tmp_path)
    crawler.move(crawler.find(), tmp_path / "out")

    assert crawler.undo(dry_run=True)
    assert names_in(tmp_path) == ["out/a.txt"]


# Removing


def test_remove_deletes_files_and_directories(tmp_path: Path) -> None:
    write_files(tmp_path, {"a.txt": "a", "sub/b.txt": "b", "c.txt": "c"})
    crawler = Crawler(tmp_path)
    crawler.scan()

    # sub/b.txt goes with its directory, which is no failure.
    removed = crawler.remove(
        [tmp_path / "a.txt", tmp_path / "sub", tmp_path / "sub/b.txt"]
    )

    assert len(removed) == 3
    assert names_in(tmp_path) == ["c.txt"]
    assert crawler.find() == [(tmp_path / "c.txt").as_posix()]


def test_remove_goes_on_and_reports(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_files(tmp_path, {"locked.txt": "a", "b.txt": "b"})

    def delete(path: str) -> None:
        if path.endswith("locked.txt"):
            raise PermissionError("access denied")
        Path(path).unlink()

    monkeypatch.setattr("crawler._transfer.delete_path", delete)
    files = [tmp_path / name for name in ("gone.txt", "locked.txt", "b.txt")]

    with pytest.raises(IncompleteError) as caught:
        Crawler(tmp_path).remove(files)

    assert list(caught.value.failed.values()) == ["missing", "access denied"]
    assert caught.value.done == [files[2].as_posix()]


def test_an_interrupted_remove_keeps_the_list_right(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_files(tmp_path, {"a.txt": "a", "b.txt": "b"})
    crawler = Crawler(tmp_path)
    files = crawler.find()

    def delete(path: str) -> None:
        if path == files[1]:
            raise KeyboardInterrupt
        Path(path).unlink()

    monkeypatch.setattr("crawler._transfer.delete_path", delete)
    with pytest.raises(KeyboardInterrupt):
        crawler.remove(files)

    assert crawler.find() == [files[1]]


def test_remove_to_the_recycle_bin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_files(tmp_path, {"a.txt": "a"})
    bin_folder = tmp_path / "bin"
    bin_folder.mkdir()

    def send(path: str) -> None:
        shutil.move(path, bin_folder)

    monkeypatch.setattr("crawler._transfer.send2trash", send)

    Crawler(tmp_path).remove([tmp_path / "a.txt"], to_trash=True)

    assert names_in(tmp_path) == ["bin/a.txt"]


def test_a_recycle_bin_that_refuses_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_files(tmp_path, {"a.txt": "a"})
    monkeypatch.setattr("crawler._transfer.send2trash", _fail)

    with pytest.raises(IncompleteError, match="access denied"):
        Crawler(tmp_path).remove([tmp_path / "a.txt"], to_trash=True)

    assert (tmp_path / "a.txt").exists()
