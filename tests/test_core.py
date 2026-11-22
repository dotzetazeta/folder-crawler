from __future__ import annotations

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
