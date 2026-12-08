from __future__ import annotations

import io
import json
import runpy
import sys
import zipfile
from pathlib import Path

import pytest

from crawler._cli import EXIT_INTERRUPTED
from crawler._cli import main


def test_find_lists_every_file_without_filters(
    sample_tree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    exit_status = main(["--root", str(sample_tree), "find"])

    printed = capsys.readouterr().out.splitlines()
    assert exit_status == 0
    assert (sample_tree / ".hidden").as_posix() in printed
    assert (sample_tree / ".venv" / "pyvenv.cfg").as_posix() in printed


def test_default_ignores_are_opt_in(
    sample_tree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["--root", str(sample_tree), "--default-ignores", "find"])

    printed = capsys.readouterr().out
    assert "node_modules" not in printed
    assert ".venv" not in printed


def test_stats_prints_json(
    sample_tree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["--root", str(sample_tree), "--ignore-dir", ".venv", "stats", "--json"])

    summary = json.loads(capsys.readouterr().out)
    assert summary["file_count"] == 9


def test_clean_cache_keeps_the_environment(sample_tree: Path) -> None:
    exit_status = main(["--root", str(sample_tree), "clean-cache"])

    assert exit_status == 0
    assert not (sample_tree / "src" / "__pycache__").exists()
    assert (sample_tree / ".venv/Lib/site-packages/pkg/__pycache__").exists()


def test_compress_and_extract_commands(
    sample_tree: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    archive = tmp_path / "docs.tar.gz"

    main(["compress", str(archive), str(sample_tree / "docs")])
    assert capsys.readouterr().out.strip() == archive.as_posix()

    main(["extract", str(archive), "--to", str(tmp_path / "out")])
    readme = tmp_path / "out" / "docs" / "readme.md"
    assert readme.as_posix() in capsys.readouterr().out.splitlines()


def test_rename_case_command(tmp_path: Path) -> None:
    source = tmp_path / "myFile.txt"
    source.write_text("x", encoding="utf-8")

    main(["--root", str(tmp_path), "rename-case", "--to", "snake", str(source)])

    assert (tmp_path / "my_file.txt").exists()


def test_errors_exit_with_status_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    exit_status = main(["--root", str(tmp_path / "missing"), "stats"])

    assert exit_status == 1
    assert "crawler: error:" in capsys.readouterr().err


def test_ctrl_c_exits_with_status_130(
    sample_tree: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def interrupt(*_args: object, **_kwargs: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr("crawler._core.Crawler.scan", interrupt)

    exit_status = main(["--root", str(sample_tree), "find"])

    assert exit_status == EXIT_INTERRUPTED
    assert "interrupted" in capsys.readouterr().err


def test_rename_command_replaces_text(tmp_path: Path) -> None:
    source = tmp_path / "IMG_001.jpg"
    source.write_text("x", encoding="utf-8")

    main(["rename", "IMG_", "photo_", str(source)])

    assert (tmp_path / "photo_001.jpg").exists()


def test_join_command_excludes_directories(sample_tree: Path, tmp_path: Path) -> None:
    bundle = tmp_path / "bundle.txt"

    main(["--root", str(sample_tree), "join", str(bundle), "--exclude-dir", "docs"])

    content = bundle.read_text(encoding="utf-8")
    assert "BEGIN FILE: a.txt" in content
    assert "docs/" not in content


def test_command_help_shows_argument_order_and_examples(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit):
        main(["compress", "-h"])

    help_text = capsys.readouterr().out
    assert "usage: crawler compress [options] ARCHIVE [SOURCE ...]" in help_text
    assert "crawler compress src.tar.gz src tests" in help_text


def _pipe(monkeypatch: pytest.MonkeyPatch, paths: list[Path]) -> None:
    """Feed `paths` to standard input as a shell pipe would."""
    lines = "".join(f"{path.as_posix()}\n" for path in paths)
    monkeypatch.setattr("sys.stdin", io.StringIO(lines))


def test_global_options_work_after_the_command(
    sample_tree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["find", "--ext", "md", "--root", str(sample_tree)])

    printed = capsys.readouterr().out.splitlines()
    assert printed == [(sample_tree / "docs" / "readme.md").as_posix()]


def test_global_options_work_before_the_command(
    sample_tree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    options = [
        "--root",
        str(sample_tree),
        "--ignore-dir",
        ".venv",
        "--sort-order",
        "desc",
    ]
    main([*options, "find", "--ext", "txt"])

    printed = capsys.readouterr().out.splitlines()
    assert printed == [
        (sample_tree / "docs" / "copy.txt").as_posix(),
        (sample_tree / "a.txt").as_posix(),
    ]


def test_remove_reads_piped_paths(
    sample_tree: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    target = sample_tree / "a.txt"
    _pipe(monkeypatch, [target])

    exit_status = main(["remove"])

    assert exit_status == 0
    assert not target.exists()
    assert capsys.readouterr().out.splitlines() == [target.as_posix()]


def test_remove_without_paths_on_a_terminal_is_an_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    terminal = io.StringIO()
    monkeypatch.setattr(terminal, "isatty", lambda: True)
    monkeypatch.setattr("sys.stdin", terminal)

    assert main(["remove"]) == 1
    assert "pipe them in" in capsys.readouterr().err


def test_piped_compress_keeps_folders_below_the_common_parent(
    sample_tree: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _pipe(monkeypatch, [sample_tree / "a.txt", sample_tree / "docs" / "readme.md"])
    archive = tmp_path / "picked.zip"

    main(["compress", str(archive)])

    with zipfile.ZipFile(archive) as zip_file:
        assert sorted(zip_file.namelist()) == ["a.txt", "docs/readme.md"]


def test_find_chain_compresses_then_moves_the_archive(
    sample_tree: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    archive = tmp_path / "texts.zip"
    destination = tmp_path / "archive"

    main(
        [
            "find",
            "--root",
            str(sample_tree),
            "--ignore-dir",
            ".venv",
            "--ext",
            "txt",
            "--compress",
            str(archive),
            "--move-to",
            str(destination),
        ]
    )

    moved = destination / "texts.zip"
    assert capsys.readouterr().out.splitlines() == [moved.as_posix()]
    with zipfile.ZipFile(moved) as zip_file:
        assert sorted(zip_file.namelist()) == ["a.txt", "docs/copy.txt"]


def test_find_chain_moves_with_unique_names(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "backups"
    destination = tmp_path / "mail"
    for relative in ("2019/outlook.pst", "2020/Outlook.PST", "laptop/cache.ost"):
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(relative, encoding="utf-8")

    main(
        [
            "find",
            "--root",
            str(root),
            "--ext",
            "pst",
            "ost",
            "--move-to",
            str(destination),
            "--unique-names",
        ]
    )

    names = sorted(Path(line).name for line in capsys.readouterr().out.splitlines())
    # find sorts by name, then by path, so 2019/outlook.pst comes first and keeps
    # its name.
    assert names == ["Outlook-01.PST", "cache.ost", "outlook.pst"]


def test_move_command_with_unique_names(
    sample_tree: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    destination = tmp_path / "sorted"
    destination.mkdir()
    (destination / "a.txt").write_text("old", encoding="utf-8")

    exit_status = main(
        ["move", str(sample_tree / "a.txt"), "--to", str(destination), "--unique-names"]
    )

    assert exit_status == 0
    assert capsys.readouterr().out.splitlines() == [
        (destination / "a-01.txt").as_posix()
    ]
    assert (destination / "a.txt").read_text(encoding="utf-8") == "old"


def test_move_command_rejects_overwrite_with_unique_names(
    sample_tree: Path, tmp_path: Path
) -> None:
    arguments = ["move", str(sample_tree / "a.txt"), "--to", str(tmp_path)]

    exit_status = main([*arguments, "--overwrite", "--unique-names"])

    assert exit_status == 1
    assert (sample_tree / "a.txt").exists()


def test_copy_command_with_unique_names(
    sample_tree: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    destination = tmp_path / "backup"
    destination.mkdir()
    (destination / "a.txt").write_text("old", encoding="utf-8")

    exit_status = main(
        ["copy", str(sample_tree / "a.txt"), "--to", str(destination), "--unique-names"]
    )

    assert exit_status == 0
    assert capsys.readouterr().out.splitlines() == [
        (destination / "a-01.txt").as_posix()
    ]
    assert (destination / "a.txt").read_text(encoding="utf-8") == "old"
    assert (sample_tree / "a.txt").exists()


def test_find_chain_copies_then_renames_the_copies(
    sample_tree: Path, tmp_path: Path
) -> None:
    destination = tmp_path / "backup"

    main(
        [
            "find",
            "--root",
            str(sample_tree),
            "--ignore-dir",
            ".venv",
            "--ext",
            "txt",
            "--copy-to",
            str(destination),
            "--rename",
            "copy",
            "second",
        ]
    )

    assert sorted(path.name for path in destination.iterdir()) == [
        "a.txt",
        "second.txt",
    ]
    assert (sample_tree / "docs" / "copy.txt").exists()


def test_find_chain_removes_matches(sample_tree: Path) -> None:
    main(["find", "--root", str(sample_tree), "--ext", "pyc", "--remove"])

    assert not (sample_tree / "src" / "stale.pyc").exists()
    assert (sample_tree / "a.txt").exists()


def test_chain_dry_run_changes_nothing(sample_tree: Path) -> None:
    main(["find", "--root", str(sample_tree), "--ext", "pyc", "--remove", "--dry-run"])

    assert (sample_tree / "src" / "stale.pyc").exists()


def test_remove_must_be_the_last_step(
    sample_tree: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    arguments = ["find", "--root", str(sample_tree), "--ext", "txt"]
    exit_status = main([*arguments, "--remove", "--move-to", str(tmp_path)])

    assert exit_status == 1
    assert "must be the last step" in capsys.readouterr().err
    assert (sample_tree / "a.txt").exists()


def test_chained_rename_passes_unchanged_files_on(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in ("IMG_1.jpg", "keep.jpg"):
        (tmp_path / name).write_text("x", encoding="utf-8")

    main(["find", "--root", str(tmp_path), "--rename", "IMG_", "photo_"])

    printed = capsys.readouterr().out.splitlines()
    assert printed == [
        (tmp_path / "photo_1.jpg").as_posix(),
        (tmp_path / "keep.jpg").as_posix(),
    ]


def test_find_glob_with_a_path_and_ignore_case(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "old" / "Temp" / "sub").mkdir(parents=True)
    (tmp_path / "old" / "Temp" / "a.txt").write_text("a")
    (tmp_path / "old" / "Temp" / "sub" / "b.txt").write_text("b")
    (tmp_path / "other.txt").write_text("c")

    main(["find", "--root", str(tmp_path), "--glob", "old/temp/**", "-i"])

    printed = sorted(capsys.readouterr().out.splitlines())
    assert printed == [
        (tmp_path / "old" / "Temp" / "a.txt").as_posix(),
        (tmp_path / "old" / "Temp" / "sub" / "b.txt").as_posix(),
    ]


# The printed output of each command, as a user sees it.


def _terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make standard input look like a terminal: nothing is piped in."""
    terminal = io.StringIO()
    monkeypatch.setattr(terminal, "isatty", lambda: True)
    monkeypatch.setattr("sys.stdin", terminal)


def test_tree_prints_the_tree(
    sample_tree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["--root", str(sample_tree), "tree", "--max-depth", "1", "--show-size"])

    out = capsys.readouterr().out
    assert "docs/" in out
    assert "readme.md" not in out  # below --max-depth 1
    assert "a.txt  (5.0 B)" in out


def test_tree_to_file_quietly(
    sample_tree: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    markdown = tmp_path / "tree.md"

    main(["--root", str(sample_tree), "tree", "--to-file", str(markdown), "--quiet"])

    assert capsys.readouterr().out == ""
    assert "readme.md" in markdown.read_text(encoding="utf-8")


def test_stats_prints_text(
    sample_tree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["--root", str(sample_tree), "--ignore-dir", ".venv", "stats"])

    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == f"Root: {sample_tree.as_posix()}"
    assert "Files: 9" in lines
    assert "By category:" in lines
    assert "By extension:" in lines


def test_dedupe_prints_each_group(
    sample_tree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["--root", str(sample_tree), "--ignore-dir", ".venv", "dedupe"])

    out = capsys.readouterr().out
    assert "--- duplicate group (" in out
    assert f"  {(sample_tree / 'a.txt').as_posix()}" in out
    assert f"  {(sample_tree / 'docs/copy.txt').as_posix()}" in out


def test_dedupe_by_name_has_no_size(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    for folder in ("one", "two"):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "same.txt").write_text(folder, encoding="utf-8")

    main(["--root", str(tmp_path), "dedupe", "--by", "name"])

    assert "size=n/a" in capsys.readouterr().out


def test_remove_empty_dirs_command(sample_tree: Path) -> None:
    main(["--root", str(sample_tree), "remove-empty-dirs"])

    assert not (sample_tree / "empty").exists()
    assert (sample_tree / ".git/refs/heads").is_dir()  # version control stays


def test_compress_without_sources_packs_the_root(
    sample_tree: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _terminal(monkeypatch)
    archive = tmp_path / "all.zip"

    main(["--root", str(sample_tree / "docs"), "compress", str(archive)])

    with zipfile.ZipFile(archive) as zip_file:
        assert sorted(zip_file.namelist()) == ["copy.txt", "readme.md"]


def test_strip_command_prints_the_changed_files(
    sample_tree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    script = sample_tree / "b.py"

    main(["strip", str(script), "--no-black", "--no-isort", "--no-backup"])

    assert capsys.readouterr().out.splitlines() == [script.as_posix()]
    assert "# say hi" not in script.read_text(encoding="utf-8")
    assert not (sample_tree / "b.py.bak").exists()


def test_strip_with_an_empty_pipe_does_nothing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _pipe(monkeypatch, [])

    assert main(["strip"]) == 0
    assert capsys.readouterr().out == ""


def test_join_then_split_restores_the_files(
    sample_tree: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bundle = tmp_path / "bundle.txt"
    main(["--root", str(sample_tree / "docs"), "join", str(bundle)])
    restored = tmp_path / "restored"

    main(["split", str(bundle), "--out", str(restored)])

    printed = capsys.readouterr().out.splitlines()
    assert sorted(Path(line).name for line in printed) == ["copy.txt", "readme.md"]
    assert (restored / "readme.md").read_text(encoding="utf-8") == "# Readme\n"


def test_python_m_crawler_runs_the_command_line(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["crawler", "--version"])

    with pytest.raises(SystemExit) as exit_info:
        runpy.run_module("crawler", run_name="__main__")

    assert exit_info.value.code == 0
    assert capsys.readouterr().out.startswith("crawler ")
