from __future__ import annotations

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

    monkeypatch.setattr("crawler._remove.paths.delete_path", delete)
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

    monkeypatch.setattr("crawler._remove.paths.delete_path", delete)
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

    monkeypatch.setattr("crawler._remove.paths.send2trash", send)

    Crawler(tmp_path).remove([tmp_path / "a.txt"], to_trash=True)

    assert names_in(tmp_path) == ["bin/a.txt"]


def test_a_recycle_bin_that_refuses_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_files(tmp_path, {"a.txt": "a"})
    monkeypatch.setattr("crawler._remove.paths.send2trash", _fail)

    with pytest.raises(IncompleteError, match="access denied"):
        Crawler(tmp_path).remove([tmp_path / "a.txt"], to_trash=True)

    assert (tmp_path / "a.txt").exists()
