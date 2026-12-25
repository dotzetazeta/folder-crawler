from __future__ import annotations

import logging
import os
import zipfile
from pathlib import Path

import pytest

from conftest import names_in
from conftest import write_files
from crawler import Crawler
from crawler import IncompleteError


def _relative(paths: list[str], root: Path) -> set[str]:
    prefix = f"{root.as_posix()}/"
    return {path.removeprefix(prefix) for path in paths}


def _fail(*_args: object, **_kwargs: object) -> None:
    """Stand in for a file system call that fails, such as a locked file."""
    raise PermissionError("access denied")


def test_a_missing_root_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        Crawler(tmp_path / "missing")


def test_a_file_as_root_is_an_error(tmp_path: Path) -> None:
    write_files(tmp_path, {"notes.txt": "x"})

    with pytest.raises(NotADirectoryError):
        Crawler(tmp_path / "notes.txt")


def test_no_root_means_the_current_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    assert Crawler().roots == [tmp_path.resolve().as_posix()]


def test_repr_shows_the_roots(tmp_path: Path) -> None:
    assert repr(Crawler(tmp_path)) == f"Crawler({tmp_path.as_posix()!r})"


def test_find_returns_every_file_by_default(sample_tree: Path) -> None:
    found = _relative(Crawler(sample_tree).find(), sample_tree)

    assert {".hidden", ".venv/pyvenv.cfg", "node_modules/lib.js"} <= found


def test_settings_of_the_scan(sample_tree: Path) -> None:
    flat = Crawler(sample_tree, recursive=False)
    without = Crawler(sample_tree, ignore_dirs=[".venv", ".git", "src"])

    assert _relative(flat.find(), sample_tree) == {"a.txt", "b.py", ".hidden"}
    assert "docs/readme.md" in _relative(without.find(), sample_tree)
    assert "src/stale.pyc" not in _relative(without.find(), sample_tree)


def test_several_roots_are_one_list(tmp_path: Path) -> None:
    write_files(tmp_path, {"one/b.txt": "", "two/a.txt": "", "two/deep/c.txt": ""})

    # The last root lies in the second one, and its file must not appear twice.
    crawler = Crawler(tmp_path / "one", tmp_path / "two", tmp_path / "two" / "deep")

    assert [Path(path).name for path in crawler.find()] == ["a.txt", "b.txt", "c.txt"]


def test_find_uses_the_order_of_the_crawler(tmp_path: Path) -> None:
    write_files(tmp_path, {"a.txt": "1", "b.txt": "333", "c.txt": "22"})

    found = Crawler(tmp_path, sort_by="size", sort_order="desc").find()

    assert [Path(path).name for path in found] == ["b.txt", "c.txt", "a.txt"]


def test_find_writes_the_paths_to_a_file(sample_tree: Path, tmp_path: Path) -> None:
    output = tmp_path / "results.txt"

    found = Crawler(sample_tree).find(name="readme", write_to=output)

    assert output.read_text(encoding="utf-8") == f"{found[0]}\n"


def test_scan_sees_new_files(tmp_path: Path) -> None:
    crawler = Crawler(tmp_path)
    assert crawler.find() == []
    write_files(tmp_path, {"new.txt": ""})

    assert crawler.find() == []
    assert len(crawler.scan()) == 1
    assert len(crawler.find()) == 1


def test_an_interrupted_scan_keeps_the_old_list(
    sample_tree: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    crawler = Crawler(sample_tree)
    previous = crawler.find()
    monkeypatch.setattr(crawler, "iter_paths", _interrupt)

    with pytest.raises(KeyboardInterrupt):
        crawler.scan()

    assert crawler.find() == previous


def _interrupt(*_args: object, **_kwargs: object) -> list[str]:
    raise KeyboardInterrupt


def test_group_by_category(sample_tree: Path) -> None:
    groups = Crawler(sample_tree).group_by_category()

    assert f"{sample_tree.as_posix()}/b.py" in groups["python"]
    assert f"{sample_tree.as_posix()}/docs/readme.md" in groups["documents"]


def test_stats_counts_files_and_sizes(tmp_path: Path) -> None:
    write_files(tmp_path, {"one.txt": "12345", "two.py": "123"})

    summary = Crawler(tmp_path).stats()

    assert summary.file_count == 2
    assert summary.total_size == 8
    assert summary.by_category["documents"].size == 5
    assert summary.to_dict()["total_size_human"] == "8.0 B"


def test_tree_is_text_and_can_be_written(sample_tree: Path, tmp_path: Path) -> None:
    output = tmp_path / "tree.md"

    drawing = Crawler(sample_tree).tree(max_depth=1, write_to=output)

    assert drawing.startswith("project/\n├── ")
    assert "readme.md" not in drawing
    assert drawing in output.read_text(encoding="utf-8")


def test_clean_cache_keeps_environments_working(sample_tree: Path) -> None:
    removed = Crawler(sample_tree).clean_cache()

    assert _relative(removed, sample_tree) == {"src/__pycache__", "src/stale.pyc"}
    venv_cache = ".venv/Lib/site-packages/pkg/__pycache__/__init__.cpython-313.pyc"
    assert (sample_tree / venv_cache).exists()


def test_clean_cache_updates_the_list(sample_tree: Path) -> None:
    crawler = Crawler(sample_tree)
    crawler.scan()

    crawler.clean_cache()

    found = _relative(crawler.find(), sample_tree)
    assert "src/stale.pyc" not in found
    assert "src/__pycache__/module.cpython-313.pyc" not in found


def test_clean_cache_dry_run_changes_nothing(sample_tree: Path) -> None:
    assert Crawler(sample_tree).clean_cache(dry_run=True)
    assert (sample_tree / "src/stale.pyc").exists()


def test_remove_empty_dirs_leaves_git_alone(sample_tree: Path) -> None:
    removed = Crawler(sample_tree).remove_empty_dirs()

    assert _relative(removed, sample_tree) == {"empty", "empty/nested"}
    assert (sample_tree / ".git/refs/heads").is_dir()


def test_remove_empty_dirs_refuses_a_protected_root(sample_tree: Path) -> None:
    assert Crawler(sample_tree / ".git").remove_empty_dirs() == []


def test_remove_empty_dirs_reports_what_stays(
    sample_tree: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(Path, "rmdir", _fail)

    with pytest.raises(IncompleteError, match="access denied"):
        Crawler(sample_tree).remove_empty_dirs()

    assert (sample_tree / "empty/nested").is_dir()


def test_strip_leaves_environments_alone(sample_tree: Path) -> None:
    changed = Crawler(sample_tree).strip(backup_suffix=None)

    assert _relative(changed, sample_tree) == {"b.py"}
    assert "# say hi" not in (sample_tree / "b.py").read_text(encoding="utf-8")


def test_strip_keeps_a_backup(sample_tree: Path) -> None:
    script = sample_tree / "b.py"
    original = script.read_text(encoding="utf-8")

    changed = Crawler(sample_tree).strip([script], format=False, sort_imports=False)

    assert changed == [script.as_posix()]
    assert (sample_tree / "b.py.bak").read_text(encoding="utf-8") == original


def test_strip_keeps_every_backup_and_the_line_endings(tmp_path: Path) -> None:
    script = tmp_path / "a.py"
    script.write_bytes(b'"""Text."""\r\nx = 1  # one\r\n')
    crawler = Crawler(tmp_path)

    crawler.strip([script], docstrings=False, format=False)
    crawler.strip([script], format=False)

    assert script.read_bytes() == b"x = 1\r\n"
    # The first backup is the only copy of the original.
    assert (tmp_path / "a.py.bak").read_bytes().endswith(b"# one\r\n")
    assert names_in(tmp_path) == ["a.py", "a.py-01.bak", "a.py.bak"]


def test_a_failure_of_a_cleanup_names_the_path(
    sample_tree: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("crawler._remove.paths.delete_path", _fail)

    with pytest.raises(IncompleteError) as caught:
        Crawler(sample_tree).clean_cache()

    assert len(caught.value.failed) == 2


def test_strip_dry_run_changes_nothing(sample_tree: Path) -> None:
    script = sample_tree / "b.py"
    original = script.read_text(encoding="utf-8")

    assert Crawler(sample_tree).strip([script], dry_run=True) == [script.as_posix()]
    assert script.read_text(encoding="utf-8") == original


def test_strip_reports_files_that_are_not_python(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    write_files(tmp_path, {"broken.py": "def (:\n", "clean.py": "x = 1\n"})
    (tmp_path / "good.py").write_text("x = 1  # one\n", encoding="utf-8")
    (tmp_path / "latin1.py").write_bytes("# caf\xe9\n".encode("latin-1"))

    with caplog.at_level(logging.WARNING), pytest.raises(IncompleteError) as caught:
        Crawler(tmp_path).strip()

    failed = {Path(path).name for path in caught.value.failed}
    assert failed == {"broken.py", "latin1.py"}
    assert caught.value.done == [(tmp_path / "good.py").as_posix()]


def test_join_and_split_round_trip(sample_tree: Path, tmp_path: Path) -> None:
    bundle = Crawler(sample_tree).join(tmp_path / "bundle.txt", ignore_dirs="docs")

    Crawler.split(bundle, tmp_path / "restored")

    names = names_in(tmp_path / "restored")
    assert "b.py" in names
    assert "docs/readme.md" not in names
    assert ".venv/pyvenv.cfg" not in names


def test_join_takes_extensions_and_project_files(tmp_path: Path) -> None:
    write_files(tmp_path / "in", {"a.py": "1", "b.txt": "2", "sub/pyproject.toml": "3"})

    bundle = Crawler(tmp_path / "in").join(tmp_path / "bundle.txt", extensions="py")
    Crawler.split(bundle, tmp_path / "out")

    assert names_in(tmp_path / "out") == ["a.py", "sub/pyproject.toml"]


def test_compress_keeps_the_folders_below_the_root(
    sample_tree: Path, tmp_path: Path
) -> None:
    crawler = Crawler(sample_tree)

    archive = crawler.compress(crawler.find("*.md"), tmp_path / "docs.zip")

    with zipfile.ZipFile(archive) as zip_file:
        assert zip_file.namelist() == ["docs/readme.md"]


def test_compress_with_several_roots_starts_with_their_names(tmp_path: Path) -> None:
    write_files(tmp_path, {"one/a.txt": "1", "two/a.txt": "2"})
    crawler = Crawler(tmp_path / "one", tmp_path / "two")

    archive = crawler.compress(crawler.find(), tmp_path / "both.zip")

    with zipfile.ZipFile(archive) as zip_file:
        assert zip_file.namelist() == ["one/a.txt", "two/a.txt"]


def test_compress_takes_directories_with_the_settings(tmp_path: Path) -> None:
    write_files(tmp_path, {"p/a.txt": "1", "p/skip/b.txt": "2", "p/sub/c.txt": "3"})
    crawler = Crawler(tmp_path / "p", ignore_dirs="skip")

    archive = crawler.compress([tmp_path / "p"], tmp_path / "p" / "all.zip")
    again = crawler.compress([tmp_path / "p"], archive, if_exists="overwrite")

    with zipfile.ZipFile(again) as zip_file:
        assert sorted(zip_file.namelist()) == ["a.txt", "sub/", "sub/c.txt"]


def test_compress_names_a_file_from_elsewhere(tmp_path: Path) -> None:
    write_files(tmp_path, {"p/a.txt": "1", "b.txt": "2"})

    with pytest.raises(ValueError, match=r"crawler\.compress"):
        Crawler(tmp_path / "p").compress([tmp_path / "b.txt"], tmp_path / "x.zip")
    with pytest.raises(FileNotFoundError):
        Crawler(tmp_path / "p").compress([tmp_path / "p/no.txt"], tmp_path / "x.zip")


def test_compress_updates_the_list(tmp_path: Path) -> None:
    write_files(tmp_path, {"a.log": "1", "b.txt": "2"})
    crawler = Crawler(tmp_path)

    crawler.compress(
        crawler.find("*.log"), tmp_path / "logs.zip", remove_originals=True
    )

    assert _relative(crawler.find(), tmp_path) == {"b.txt", "logs.zip"}


def test_compare(tmp_path: Path) -> None:
    write_files(tmp_path / "a", {"same": "1", "sub/new": "2", "size": "3", "text": "4"})
    write_files(tmp_path / "b", {"same": "1", "old": "2", "size": "33", "text": "5"})

    result = Crawler(tmp_path / "a").compare(tmp_path / "b")

    assert result.missing == ["sub/new"]
    assert result.extra == ["old"]
    assert result.different == ["size", "text"]
    assert not result.is_same
    assert Crawler(tmp_path / "a").compare(tmp_path / "a").is_same


def test_compare_leaves_out_the_same_folders_on_both_sides(tmp_path: Path) -> None:
    write_files(tmp_path, {"a/x": "1", "a/skip/y": "2", "b/x": "1", "b/skip/z": "3"})

    assert Crawler(tmp_path / "a", ignore_dirs="skip").compare(tmp_path / "b").is_same


def test_file_info(tmp_path: Path) -> None:
    write_files(tmp_path, {"a.jpg": "123", "b.txt": "1"})
    os.utime(tmp_path / "a.jpg", (1_600_000_000, 1_600_000_000))
    crawler = Crawler(tmp_path)

    [info] = crawler.file_info(crawler.find("*.jpg"))

    assert info.path == (tmp_path / "a.jpg").as_posix()
    assert (info.size, info.category) == (3, "images")
    assert info.modified.timestamp() == 1_600_000_000
    assert len(crawler.file_info()) == 2


@pytest.mark.parametrize("follow_symlinks", [False, True])
def test_a_link_to_itself_hides_no_other_file(
    tmp_path: Path, follow_symlinks: bool
) -> None:
    # Files made before and after the link, because the order on disk is not fixed.
    names = [f"{number:02}.pyc" for number in range(20)]
    write_files(tmp_path, dict.fromkeys(names[:10], "x"))
    try:
        (tmp_path / "loop").symlink_to("loop")
    except OSError:
        pytest.skip("this account may not make links")
    write_files(tmp_path, dict.fromkeys(names[10:], "x"))
    crawler = Crawler(tmp_path, follow_symlinks=follow_symlinks)

    assert [Path(path).name for path in crawler.find("*.pyc")] == names
    assert len(crawler.tree().splitlines()) == len([tmp_path, "loop", *names])
    assert len(crawler.clean_cache(dry_run=True)) == len(names)
