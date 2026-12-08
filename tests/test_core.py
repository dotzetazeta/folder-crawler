from __future__ import annotations

import logging
import os
import shutil
import zipfile
from pathlib import Path

import pytest

import crawler._core
from crawler import Crawler
from crawler import FileFilter
from crawler import ScanOptions
from crawler import StripOptions


def _relative(paths: list[str], root: Path) -> set[str]:
    prefix = f"{root.as_posix()}/"
    return {path.removeprefix(prefix) for path in paths}


def test_crawler_rejects_missing_root(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        Crawler(tmp_path / "missing")


def test_crawler_rejects_unknown_sort_option(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="sort_by"):
        # The value is invalid on purpose.
        Crawler(tmp_path, sort_by="color")  # type: ignore[arg-type]


def test_scan_includes_every_file_by_default(sample_tree: Path) -> None:
    crawler = Crawler(sample_tree)

    found = _relative(crawler.scan(), sample_tree)

    assert {".hidden", ".venv/pyvenv.cfg", "node_modules/lib.js"} <= found


def test_scan_keeps_previous_paths_when_interrupted(
    sample_tree: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    crawler = Crawler(sample_tree)
    previous = list(crawler.scan())

    def interrupted_walk(*_args: object, **_kwargs: object) -> list[str]:
        raise KeyboardInterrupt

    monkeypatch.setattr(crawler, "iter_paths", interrupted_walk)
    with pytest.raises(KeyboardInterrupt):
        crawler.scan()

    assert crawler.file_paths == previous


def test_find_without_filters_returns_every_file(sample_tree: Path) -> None:
    crawler = Crawler(sample_tree)

    assert crawler.find() == crawler.scan()


def test_find_applies_optional_filters(sample_tree: Path) -> None:
    crawler = Crawler(sample_tree, scan_options=ScanOptions(skip_protected=True))

    results = crawler.find(FileFilter(extensions=["txt"]))

    assert _relative(results, sample_tree) == {"a.txt", "docs/copy.txt"}


def test_find_writes_results_to_a_file(sample_tree: Path, tmp_path: Path) -> None:
    output = tmp_path / "results.txt"

    results = Crawler(sample_tree).find(FileFilter(name="readme"), write_to=output)

    assert output.read_text(encoding="utf-8") == f"{results[0]}\n"


def test_find_duplicates_groups_identical_content(sample_tree: Path) -> None:
    groups = Crawler(sample_tree).find_duplicates()

    alpha_group = next(group for group in groups if group.size == len("alpha"))
    assert _relative(alpha_group.files, sample_tree) == {
        "a.txt",
        "docs/copy.txt",
        ".venv/Lib/site-packages/pkg/data.txt",
    }


def test_find_duplicates_never_removes_protected_files(sample_tree: Path) -> None:
    crawler = Crawler(sample_tree)

    crawler.find_duplicates(remove=True, keep="first")

    assert (sample_tree / ".venv/Lib/site-packages/pkg/data.txt").exists()
    remaining = [
        (sample_tree / "a.txt").exists(),
        (sample_tree / "docs/copy.txt").exists(),
    ]
    assert sorted(remaining) == [False, True]


def test_clear_cache_keeps_environments_working(sample_tree: Path) -> None:
    crawler = Crawler(sample_tree)

    removed = crawler.clear_cache()

    assert _relative(removed, sample_tree) == {"src/__pycache__", "src/stale.pyc"}
    venv_cache = ".venv/Lib/site-packages/pkg/__pycache__/__init__.cpython-313.pyc"
    assert (sample_tree / venv_cache).exists()
    assert (sample_tree / ".venv/Lib/site-packages/pkg-1.0.dist-info").exists()


def test_clear_cache_dry_run_changes_nothing(sample_tree: Path) -> None:
    removed = Crawler(sample_tree).clear_cache(dry_run=True)

    assert removed
    assert (sample_tree / "src/stale.pyc").exists()


def test_clear_cache_updates_scanned_paths(sample_tree: Path) -> None:
    crawler = Crawler(sample_tree)
    crawler.scan()

    crawler.clear_cache()

    found = _relative(crawler.file_paths, sample_tree)
    assert "src/stale.pyc" not in found
    assert "src/__pycache__/module.cpython-313.pyc" not in found


def test_remove_empty_dirs_leaves_git_and_environments_alone(
    sample_tree: Path,
) -> None:
    removed = Crawler(sample_tree).remove_empty_dirs()

    assert _relative(removed, sample_tree) == {"empty", "empty/nested"}
    assert (sample_tree / ".git/refs/heads").is_dir()


def test_remove_keeps_scanned_paths_in_step_when_interrupted(
    sample_tree: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    crawler = Crawler(sample_tree)
    crawler.scan()
    first = sample_tree / "a.txt"
    second = sample_tree / "b.py"
    calls: list[str] = []

    def delete_then_interrupt(path: str) -> None:
        calls.append(path)
        if len(calls) > 1:
            raise KeyboardInterrupt
        Path(path).unlink()

    monkeypatch.setattr("crawler._core.delete_path", delete_then_interrupt)
    with pytest.raises(KeyboardInterrupt):
        crawler.remove([first, second])

    assert first.as_posix() not in crawler.file_paths
    assert second.as_posix() in crawler.file_paths


def test_move_skips_existing_targets(sample_tree: Path, tmp_path: Path) -> None:
    destination = tmp_path / "sorted"
    destination.mkdir()
    (destination / "a.txt").write_text("other", encoding="utf-8")

    moved = Crawler(sample_tree).move([sample_tree / "a.txt"], destination)

    assert moved == []
    assert (sample_tree / "a.txt").exists()


def test_move_updates_scanned_paths(sample_tree: Path) -> None:
    crawler = Crawler(sample_tree)
    crawler.scan()

    moved = crawler.move([sample_tree / "a.txt"], sample_tree / "archive")

    assert moved == [(sample_tree / "archive" / "a.txt").as_posix()]
    assert moved[0] in crawler.file_paths
    assert (sample_tree / "a.txt").as_posix() not in crawler.file_paths


def test_batch_rename_replaces_text_in_names(sample_tree: Path) -> None:
    renamed = Crawler(sample_tree).batch_rename([sample_tree / "a.txt"], "a", "z")

    assert renamed == [
        ((sample_tree / "a.txt").as_posix(), (sample_tree / "z.txt").as_posix())
    ]
    assert (sample_tree / "z.txt").exists()


def test_rename_case_converts_the_stem_only(tmp_path: Path) -> None:
    (tmp_path / "myReport.PDF").write_text("x", encoding="utf-8")

    Crawler(tmp_path).rename_case([tmp_path / "myReport.PDF"], "snake")

    assert [path.name for path in tmp_path.iterdir()] == ["my_report.PDF"]


def test_rename_case_handles_case_only_changes(tmp_path: Path) -> None:
    (tmp_path / "report.txt").write_text("x", encoding="utf-8")

    Crawler(tmp_path).rename_case([tmp_path / "report.txt"], "pascal")

    assert [path.name for path in tmp_path.iterdir()] == ["Report.txt"]


def test_stats_counts_files_and_sizes(tmp_path: Path) -> None:
    (tmp_path / "one.txt").write_text("12345", encoding="utf-8")
    (tmp_path / "two.py").write_text("123", encoding="utf-8")

    summary = Crawler(tmp_path).stats()

    assert summary.file_count == 2
    assert summary.total_size == 8
    assert summary.by_category["documents"].size == 5
    assert summary.to_dict()["total_size_human"] == "8.0 B"


def test_write_tree_writes_markdown(sample_tree: Path, tmp_path: Path) -> None:
    output = tmp_path / "tree.md"

    lines = Crawler(sample_tree).write_tree(output, max_depth=1)

    content = output.read_text(encoding="utf-8")
    assert content.startswith("# Directory tree of")
    assert lines[0] in content


def test_strip_skips_files_in_environments(sample_tree: Path) -> None:
    changed = Crawler(sample_tree).strip_comments_and_docstrings(backup_suffix=None)

    assert _relative(changed, sample_tree) == {"b.py"}
    assert "# say hi" not in (sample_tree / "b.py").read_text(encoding="utf-8")


def test_join_and_split_round_trip(sample_tree: Path, tmp_path: Path) -> None:
    crawler = Crawler(sample_tree)
    bundle = crawler.join_package(tmp_path / "bundle.txt")

    restored = Crawler.split_package(bundle, tmp_path / "restored")

    names = _relative(restored, (tmp_path / "restored").resolve())
    assert "docs/readme.md" in names
    assert not any(name.startswith((".venv/", ".git/")) for name in names)
    restored_readme = tmp_path / "restored" / "docs" / "readme.md"
    assert restored_readme.read_text(encoding="utf-8") == "# Readme\n"


def test_compress_keeps_layout_relative_to_root(
    sample_tree: Path, tmp_path: Path
) -> None:
    crawler = Crawler(sample_tree)
    files = crawler.find(FileFilter(extensions=["md"]))

    archive = crawler.compress(tmp_path / "docs.zip", files)

    with zipfile.ZipFile(archive) as zip_file:
        assert zip_file.namelist() == ["docs/readme.md"]


def test_move_with_unique_names_never_skips_or_overwrites(tmp_path: Path) -> None:
    source = tmp_path / "source"
    destination = tmp_path / "sorted"
    for relative in ("a/mail.pst", "b/Mail.pst", "c/mail.pst"):
        path = source / relative
        path.parent.mkdir(parents=True)
        path.write_text(relative, encoding="utf-8")
    destination.mkdir()
    (destination / "mail.pst").write_text("old", encoding="utf-8")
    files = [source / "a/mail.pst", source / "b/Mail.pst", source / "c/mail.pst"]

    moved = Crawler(source).move(files, destination, unique_names=True)

    names = [Path(path).name for path in moved]
    assert names == ["mail-01.pst", "Mail-02.pst", "mail-03.pst"]
    assert (destination / "mail.pst").read_text(encoding="utf-8") == "old"
    assert (destination / "Mail-02.pst").read_text(encoding="utf-8") == "b/Mail.pst"
    assert not (source / "a/mail.pst").exists()


def test_move_with_unique_names_dry_run_plans_the_same_names(tmp_path: Path) -> None:
    source = tmp_path / "source"
    (source / "a").mkdir(parents=True)
    (source / "b").mkdir()
    (source / "a/x.txt").write_text("a", encoding="utf-8")
    (source / "b/x.txt").write_text("b", encoding="utf-8")
    files = [source / "a/x.txt", source / "b/x.txt"]
    crawler = Crawler(source)

    planned = crawler.move(files, tmp_path / "out", unique_names=True, dry_run=True)
    moved = crawler.move(files, tmp_path / "out", unique_names=True)

    assert planned == moved
    assert [Path(path).name for path in moved] == ["x.txt", "x-01.txt"]


def test_move_with_unique_names_keeps_files_already_in_destination(
    tmp_path: Path,
) -> None:
    (tmp_path / "a.txt").write_text("a", encoding="utf-8")

    moved = Crawler(tmp_path).move([tmp_path / "a.txt"], tmp_path, unique_names=True)

    assert moved == [(tmp_path / "a.txt").as_posix()]
    assert (tmp_path / "a.txt").exists()
    assert not (tmp_path / "a-01.txt").exists()


def test_move_refuses_overwrite_with_unique_names(sample_tree: Path) -> None:
    with pytest.raises(ValueError, match="unique_names"):
        Crawler(sample_tree).move(
            [sample_tree / "a.txt"], sample_tree, overwrite=True, unique_names=True
        )


def test_move_with_unique_names_renumbers_a_target_that_appears_late(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "a.txt"
    source.write_text("mine", encoding="utf-8")
    destination = tmp_path / "out"
    crawler = Crawler(tmp_path)
    relocate = crawler._relocate

    def relocate_after_a_clash(
        *args: object, **kwargs: object
    ) -> list[tuple[str, str]]:
        # Another program creates the planned target before the move starts.
        (destination / "a.txt").write_text("theirs", encoding="utf-8")
        return relocate(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(crawler, "_relocate", relocate_after_a_clash)

    moved = crawler.move([source], destination, unique_names=True)

    assert moved == [(destination / "a-01.txt").as_posix()]
    assert (destination / "a.txt").read_text(encoding="utf-8") == "theirs"


def test_copy_keeps_the_source_and_skips_existing_targets(
    sample_tree: Path, tmp_path: Path
) -> None:
    destination = tmp_path / "backup"
    destination.mkdir()
    (destination / "b.py").write_text("other", encoding="utf-8")
    crawler = Crawler(sample_tree)
    crawler.scan()

    copied = crawler.copy([sample_tree / "a.txt", sample_tree / "b.py"], destination)

    assert copied == [(destination / "a.txt").as_posix()]
    assert (destination / "a.txt").read_text(encoding="utf-8") == "alpha"
    assert (destination / "b.py").read_text(encoding="utf-8") == "other"
    assert (sample_tree / "a.txt").as_posix() in crawler.file_paths
    assert list(destination.glob(".*.part")) == []


def test_copy_with_unique_names_never_skips_or_overwrites(sample_tree: Path) -> None:
    crawler = Crawler(sample_tree)
    files = [sample_tree / "a.txt", sample_tree / "docs" / "copy.txt"]

    first = crawler.copy(files, sample_tree / "docs", unique_names=True)
    second = crawler.copy([sample_tree / "a.txt"], sample_tree, unique_names=True)

    assert [Path(path).name for path in first] == ["a.txt", "copy-01.txt"]
    assert [Path(path).name for path in second] == ["a-01.txt"]
    assert (sample_tree / "docs" / "copy.txt").read_text(encoding="utf-8") == "alpha"
    assert (sample_tree / "a.txt").exists()


def test_copy_keeps_the_modification_time(sample_tree: Path, tmp_path: Path) -> None:
    source = sample_tree / "a.txt"
    os.utime(source, (1_600_000_000, 1_600_000_000))

    copied = Crawler(sample_tree).copy([source], tmp_path / "backup")

    assert Path(copied[0]).stat().st_mtime == 1_600_000_000


def test_copy_dry_run_changes_nothing(sample_tree: Path, tmp_path: Path) -> None:
    destination = tmp_path / "backup"

    copied = Crawler(sample_tree).copy(
        [sample_tree / "a.txt"], destination, unique_names=True, dry_run=True
    )

    assert copied == [(destination / "a.txt").as_posix()]
    assert not destination.exists()


def test_copy_refuses_overwrite_with_unique_names(sample_tree: Path) -> None:
    with pytest.raises(ValueError, match="unique_names"):
        Crawler(sample_tree).copy(
            [sample_tree / "a.txt"], sample_tree, overwrite=True, unique_names=True
        )


# Error handling and less common paths. Each test shows one way a call can go
# wrong, or one option, and what the crawler does about it.


def _fail(*_args: object, **_kwargs: object) -> None:
    """Stand in for a file system call that fails, such as a locked file."""
    raise PermissionError("access denied")


def test_crawler_rejects_a_file_as_root(tmp_path: Path) -> None:
    file_path = tmp_path / "notes.txt"
    file_path.write_text("x", encoding="utf-8")

    with pytest.raises(NotADirectoryError):
        Crawler(file_path)


def test_repr_shows_the_root_and_the_sort_options(tmp_path: Path) -> None:
    crawler = Crawler(tmp_path, sort_by="size", sort_order="desc")

    text = repr(crawler)

    assert text.startswith(f"Crawler(root={tmp_path.as_posix()!r}")
    assert "sort_by='size', sort_order='desc'" in text


def test_group_by_category(sample_tree: Path) -> None:
    groups = Crawler(sample_tree).group_by_category()

    assert f"{sample_tree.as_posix()}/b.py" in groups["python"]
    assert f"{sample_tree.as_posix()}/docs/readme.md" in groups["documents"]


def test_find_with_a_size_filter_reads_file_sizes(sample_tree: Path) -> None:
    crawler = Crawler(sample_tree)

    found = _relative(crawler.find(FileFilter(min_size=40)), sample_tree)

    assert found == {"b.py"}


def test_remove_skips_missing_paths(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    missing = tmp_path / "gone.txt"

    with caplog.at_level(logging.WARNING):
        removed = Crawler(tmp_path).remove([missing])

    assert removed == []
    assert "Skipping (missing)" in caplog.text


def test_remove_goes_on_when_a_file_cannot_be_deleted(
    sample_tree: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(crawler._core, "delete_path", _fail)

    with caplog.at_level(logging.WARNING):
        removed = Crawler(sample_tree).remove([sample_tree / "a.txt"])

    assert removed == []
    assert (sample_tree / "a.txt").exists()
    assert "Could not remove" in caplog.text


def test_remove_empty_dirs_refuses_a_protected_root(sample_tree: Path) -> None:
    repository = Crawler(sample_tree / ".git")

    assert repository.remove_empty_dirs() == []
    assert (sample_tree / ".git/refs/heads").is_dir()


def test_remove_empty_dirs_goes_on_when_a_directory_cannot_be_removed(
    sample_tree: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(Path, "rmdir", _fail)

    removed = Crawler(sample_tree).remove_empty_dirs()

    assert removed == []
    assert (sample_tree / "empty/nested").is_dir()


def test_batch_rename_with_a_regular_expression(tmp_path: Path) -> None:
    (tmp_path / "IMG_0001.jpg").write_text("x", encoding="utf-8")
    crawler = Crawler(tmp_path)

    renamed = crawler.batch_rename(
        crawler.scan(), r"IMG_(\d+)", r"photo-\1", regex=True
    )

    assert [Path(new).name for _old, new in renamed] == ["photo-0001.jpg"]


def test_find_duplicates_never_removes_the_only_copy_outside_an_environment(
    sample_tree: Path,
) -> None:
    # pkg/data.txt in .venv is protected, so of its group only a.txt and
    # docs/copy.txt can go, and the first of those two stays.
    Crawler(sample_tree).find_duplicates(remove=True)

    assert (sample_tree / "a.txt").exists()
    assert not (sample_tree / "docs/copy.txt").exists()
    assert (sample_tree / ".venv/Lib/site-packages/pkg/data.txt").exists()


def test_find_duplicates_skips_a_group_with_one_unprotected_file(
    sample_tree: Path,
) -> None:
    (sample_tree / ".venv/Lib/site-packages/pkg/extra.md").write_text(
        "# Readme\n", encoding="utf-8"
    )

    Crawler(sample_tree).find_duplicates(remove=True)

    assert (sample_tree / "docs/readme.md").exists()


def test_move_reports_a_file_that_cannot_be_moved(
    sample_tree: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setattr(shutil, "move", _fail)

    with caplog.at_level(logging.WARNING):
        moved = Crawler(sample_tree).move([sample_tree / "a.txt"], tmp_path / "out")

    assert moved == []
    assert "Could not move" in caplog.text


def test_copy_reports_a_file_that_cannot_be_copied(
    sample_tree: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setattr(shutil, "copy2", _fail)
    destination = tmp_path / "out"

    with caplog.at_level(logging.WARNING):
        copied = Crawler(sample_tree).copy([sample_tree / "a.txt"], destination)

    assert copied == []
    assert "Could not copy" in caplog.text
    assert list(destination.iterdir()) == []  # no partial file is left


def test_copy_copies_a_directory_with_its_contents(
    sample_tree: Path, tmp_path: Path
) -> None:
    destination = tmp_path / "out"

    copied = Crawler(sample_tree).copy([sample_tree / "docs"], destination)

    assert copied == [f"{destination.as_posix()}/docs"]
    assert (destination / "docs/readme.md").read_text(encoding="utf-8") == "# Readme\n"


def test_strip_given_files_keeps_a_backup(sample_tree: Path) -> None:
    script = sample_tree / "b.py"
    original = script.read_text(encoding="utf-8")
    options = StripOptions(run_black=False, run_isort=False)

    changed = Crawler(sample_tree).strip_comments_and_docstrings(
        [script], options=options
    )

    assert changed == [script.as_posix()]
    assert "# say hi" not in script.read_text(encoding="utf-8")
    assert (sample_tree / "b.py.bak").read_text(encoding="utf-8") == original


def test_strip_dry_run_changes_nothing(sample_tree: Path) -> None:
    script = sample_tree / "b.py"
    original = script.read_text(encoding="utf-8")

    changed = Crawler(sample_tree).strip_comments_and_docstrings([script], dry_run=True)

    assert changed == [script.as_posix()]
    assert script.read_text(encoding="utf-8") == original
    assert not (sample_tree / "b.py.bak").exists()


def test_strip_skips_unchanged_unreadable_and_invalid_files(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    clean = tmp_path / "clean.py"
    clean.write_text("x = 1", encoding="utf-8")  # already stripped
    latin1 = tmp_path / "latin1.py"
    latin1.write_bytes("# caf\xe9\n".encode("latin-1"))
    broken = tmp_path / "broken.py"
    broken.write_text("def (:\n", encoding="utf-8")
    options = StripOptions(run_black=False, run_isort=False)

    with caplog.at_level(logging.WARNING):
        changed = Crawler(tmp_path).strip_comments_and_docstrings(
            [clean, latin1, broken], options=options
        )

    assert changed == []
    assert "Skipping unreadable file" in caplog.text
    assert "Skipping invalid Python file" in caplog.text
