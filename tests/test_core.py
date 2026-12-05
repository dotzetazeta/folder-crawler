from __future__ import annotations

import os
import zipfile
from pathlib import Path

import pytest

from crawler import Crawler
from crawler import FileFilter
from crawler import ScanOptions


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
