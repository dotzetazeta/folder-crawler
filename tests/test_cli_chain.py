from __future__ import annotations

import csv
import io
import json
import os
import zipfile
from pathlib import Path

import pytest

from conftest import FakeExifTool
from conftest import names_in
from conftest import write_files
from crawler._cli import main
from crawler._cli.app import EXIT_INTERRUPTED
from crawler._cli.chain import read_input_paths
from crawler._cli.journal import journal_path

# The chain steps, failures, `undo` and the tables of the command line.


def _run(*arguments: object) -> int:
    return main([str(argument) for argument in arguments])


def _pipe(monkeypatch: pytest.MonkeyPatch, *paths: object) -> None:
    lines = "".join(f"{path}\n" for path in paths)
    monkeypatch.setattr("sys.stdin", io.StringIO(lines))


def test_find_compresses_then_moves_the_archive(
    sample_tree: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _run(
        *("find", "--root", sample_tree, "--ignore-dir", ".venv", "--ext", "txt"),
        *("--compress", tmp_path / "texts.zip", "--move-to", tmp_path / "archive"),
    )

    moved = tmp_path / "archive" / "texts.zip"
    assert capsys.readouterr().out.splitlines() == [moved.as_posix()]
    with zipfile.ZipFile(moved) as zip_file:
        assert sorted(zip_file.namelist()) == ["a.txt", "docs/copy.txt"]


def test_find_moves_with_numbered_names(tmp_path: Path) -> None:
    write_files(tmp_path / "old", {"2019/outlook.pst": "1", "2020/Outlook.PST": "2"})

    _run(
        *("find", "--root", tmp_path / "old", "--ext", "pst"),
        *("--move-to", tmp_path / "mail", "--if-exists", "rename"),
    )

    assert names_in(tmp_path) == ["mail/Outlook-01.PST", "mail/outlook.pst"]


def test_a_taken_name_stops_with_status_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_files(tmp_path, {"a.txt": "new", "out/a.txt": "old"})

    status = _run("move", tmp_path / "a.txt", "--to", tmp_path / "out")

    assert status == 1
    assert "Nothing changed" in capsys.readouterr().err
    assert names_in(tmp_path) == ["a.txt", "out/a.txt"]


def test_failed_paths_are_listed_and_the_others_go_on(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_files(tmp_path, {"a.txt": "a"})
    gone, found = tmp_path / "gone.txt", tmp_path / "a.txt"

    status = _run("move", gone, found, "--to", tmp_path / "x", "--rename-to", "{name}!")

    captured = capsys.readouterr()
    assert status == 1
    assert "would drop the extension" in captured.err

    found = tmp_path / "x" / "a.txt"
    status = _run("move", gone, found, "--to", tmp_path, "--replace", "a", "b")

    captured = capsys.readouterr()
    assert status == 1
    assert f"{gone.as_posix()}: missing" in captured.err
    assert "Traceback" not in captured.err
    assert captured.out.splitlines() == [(tmp_path / "b.txt").as_posix()]


def test_remove_reports_a_missing_path(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_files(tmp_path, {"a.txt": "a"})

    assert _run("remove", tmp_path / "gone.txt", tmp_path / "a.txt") == 1

    captured = capsys.readouterr()
    assert "gone.txt: missing" in captured.err
    assert captured.out.splitlines() == [(tmp_path / "a.txt").as_posix()]


def test_a_misspelled_value_is_a_usage_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as caught:
        _run("move", tmp_path, "--to", tmp_path, "--if-exists", "owerwrite")

    assert caught.value.code == 2
    assert "overwrite" in capsys.readouterr().err


def test_copy_then_rename_works_on_the_copies(tmp_path: Path) -> None:
    write_files(tmp_path, {"in/IMG_1.jpg": "1", "in/keep.jpg": "2"})

    _run(
        *("find", "--root", tmp_path / "in", "--copy-to", tmp_path / "out"),
        *("--replace", "IMG_", "photo_"),
    )

    assert names_in(tmp_path / "out") == ["keep.jpg", "photo_1.jpg"]
    assert names_in(tmp_path / "in") == ["IMG_1.jpg", "keep.jpg"]


def test_rename_with_a_pattern_from_a_pipe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    write_files(tmp_path, {"b.pdf": "", "a.pdf": ""})
    _pipe(monkeypatch, tmp_path / "b.pdf", tmp_path / "a.pdf")

    _run("rename", "--to", "scan-{number:02}{extension}")

    assert capsys.readouterr().out.splitlines() == [
        (tmp_path / "scan-01.pdf").as_posix(),
        (tmp_path / "scan-02.pdf").as_posix(),
    ]


def test_rename_with_a_regular_expression(tmp_path: Path) -> None:
    write_files(tmp_path, {"my  old file.txt": ""})
    path = tmp_path / "my  old file.txt"

    _run("rename", path, "--replace", r"\s+", "_", "--replace-regex")

    assert names_in(tmp_path) == ["my_old_file.txt"]


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ([], "--to PATTERN or --replace"),
        (["--replace", "", "x"], "is empty"),
        (["--replace", "(", "x", "--replace-regex"], "regular expression"),
        (["--replace", "a", r"\9", "--replace-regex"], "Not a replacement"),
    ],
)
def test_rename_explains_a_wrong_line(
    tmp_path: Path,
    options: list[str],
    message: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    write_files(tmp_path, {"a.txt": ""})

    assert _run("rename", tmp_path / "a.txt", *options) == 1

    assert message in capsys.readouterr().err
    assert names_in(tmp_path) == ["a.txt"]


def test_moving_into_subfolders(tmp_path: Path) -> None:
    write_files(tmp_path / "in", {"a.jpg": "", "b.txt": ""})

    _run(
        *("find", "--root", tmp_path / "in", "--move-to", tmp_path / "out"),
        *("--subfolder", "{category}"),
    )

    assert names_in(tmp_path) == ["out/documents/b.txt", "out/images/a.jpg"]


def test_find_and_compress_removes_the_originals(tmp_path: Path) -> None:
    write_files(tmp_path, {"a.log": "1", "b.txt": "2"})

    _run(
        *("find", "--root", tmp_path, "--ext", "log"),
        *("--compress", tmp_path / "logs.zip", "--remove-originals"),
    )

    assert names_in(tmp_path) == ["b.txt", "logs.zip"]


def test_compress_then_remove_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_files(tmp_path, {"a.log": "1"})
    archive = tmp_path / "logs.zip"

    assert _run("find", "--root", tmp_path, "--compress", archive, "--remove") == 1

    assert "--remove-originals" in capsys.readouterr().err
    assert names_in(tmp_path) == ["a.log"]


def test_nothing_found_makes_no_archive(tmp_path: Path) -> None:
    archive = tmp_path / "none.zip"

    assert _run("find", "*.log", "--root", tmp_path, "--compress", archive) == 0

    assert names_in(tmp_path) == []


def test_find_remove_to_the_recycle_bin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_files(tmp_path, {"a.log": "1"})
    sent: list[str] = []
    monkeypatch.setattr("crawler._transfer.send2trash", sent.append)

    _run("find", "--root", tmp_path, "--remove", "--to-trash")

    assert sent == [os.path.normpath(tmp_path / "a.log")]


# undo


def test_undo_takes_back_changes_one_after_another(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_files(tmp_path, {"in/a.txt": "a", "in/b.txt": "b"})
    _run("find", "--root", tmp_path / "in", "--move-to", tmp_path / "out")
    _run(
        *("find", "--root", tmp_path / "out", "--replace", ".txt", ".md"),
        *("--move-to", tmp_path / "docs"),
    )

    assert _run("undo", "--dry-run") == 0
    assert names_in(tmp_path) == ["docs/a.md", "docs/b.md"]
    assert _run("undo") == 0
    assert names_in(tmp_path) == ["out/a.txt", "out/b.txt"]
    assert _run("undo") == 0
    assert names_in(tmp_path) == ["in/a.txt", "in/b.txt"]
    assert _run("undo") == 1
    assert "no move or rename to undo" in capsys.readouterr().err


def test_undo_keeps_what_it_could_not_take_back(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_files(tmp_path, {"in/a.txt": "a", "in/b.txt": "b"})
    _run("find", "--root", tmp_path / "in", "--move-to", tmp_path / "out")
    write_files(tmp_path, {"in/a.txt": "new"})

    assert _run("undo") == 1
    assert "exists" in capsys.readouterr().err
    (tmp_path / "in/a.txt").unlink()
    assert _run("undo") == 0

    assert names_in(tmp_path) == ["in/a.txt", "in/b.txt"]


def test_undo_after_an_interrupted_move(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_files(tmp_path, {"in/a.txt": "a", "in/b.txt": "b"})
    replace = os.replace

    def replace_once(source: str, target: str) -> None:
        if str(source).endswith("b.txt"):
            raise KeyboardInterrupt
        replace(source, target)

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", replace_once)
        status = _run("find", "--root", tmp_path / "in", "--move-to", tmp_path / "out")

    assert status == EXIT_INTERRUPTED
    assert names_in(tmp_path) == ["in/b.txt", "out/a.txt"]
    assert _run("undo") == 0
    assert names_in(tmp_path) == ["in/a.txt", "in/b.txt"]


def test_the_journal_keeps_the_last_changes(tmp_path: Path, journal: Path) -> None:
    write_files(tmp_path, {"0.txt": ""})
    for number in range(25):
        path = tmp_path / f"{number}.txt"
        _run("rename", path, "--to", f"{number + 1}{{extension}}")

    assert len(json.loads(journal.read_text(encoding="utf-8"))) == 20


def test_a_damaged_journal_does_not_stop_a_move(
    tmp_path: Path, journal: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_files(tmp_path, {"a.txt": ""})
    journal.write_text("{", encoding="utf-8")

    assert _run("move", tmp_path / "a.txt", "--to", tmp_path / "out") == 0
    assert names_in(tmp_path) == ["out/a.txt"]
    assert _run("undo") == 1
    assert "Damaged journal" in capsys.readouterr().err


# Tables and archives


def test_find_writes_a_table(
    tmp_path: Path, exiftool: FakeExifTool, capsys: pytest.CaptureFixture[str]
) -> None:
    write_files(tmp_path / "in", {"a.docx": "123", "b.docx": ""})
    exiftool.table = {"a.docx": {"Author": "Ada"}}
    table = tmp_path / "files.csv"

    _run(
        *("find", "--root", tmp_path / "in", "--format", "csv", "--write-to", table),
        *("--show-property", "author", "--quiet"),
    )

    assert capsys.readouterr().out == ""
    with table.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert [row["Author"] for row in rows] == ["Ada", ""]
    assert rows[0]["size"] == "3"
    assert list(rows[0]) == ["path", "size", "modified", "category", "Author"]


def test_find_prints_json(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write_files(tmp_path, {"a.jpg": "123"})

    _run("find", "--root", tmp_path, "--format", "json")

    [row] = json.loads(capsys.readouterr().out)
    assert (row["size"], row["category"]) == (3, "images")


def test_an_empty_table_has_its_header(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _run("find", "--root", tmp_path, "--format", "csv")

    assert capsys.readouterr().out == "path,size,modified,category\n"


def test_find_by_property(
    tmp_path: Path, exiftool: FakeExifTool, capsys: pytest.CaptureFixture[str]
) -> None:
    write_files(tmp_path, {"a.docx": "", "b.docx": ""})
    exiftool.table = {"a.docx": {"Author": "Ada Lovelace"}}

    _run("find", "--root", tmp_path, "--property", "Author=*ada*")

    assert capsys.readouterr().out.splitlines() == [(tmp_path / "a.docx").as_posix()]


@pytest.mark.parametrize(
    ("options", "message"),
    [
        (["--property", "Author"], "NAME=PATTERN"),
        (["--show-property", "Author"], "--format csv"),
        (["--inside-archives", "--remove"], "only lists files"),
    ],
)
def test_find_explains_options_that_do_not_fit(
    tmp_path: Path,
    options: list[str],
    message: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    write_files(tmp_path, {"a.txt": ""})

    assert _run("find", "--root", tmp_path, *options) == 1

    assert message in capsys.readouterr().err
    assert names_in(tmp_path) == ["a.txt"]


def test_find_inside_archives_then_extract_the_member(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_files(tmp_path, {"docs/plan.txt": "plan", "docs/other.txt": ""})
    archive = tmp_path / "docs.zip"
    _run("compress", archive, tmp_path / "docs", "--root", tmp_path)
    capsys.readouterr()

    _run("find", "plan*", "--root", tmp_path, "--inside-archives")
    assert capsys.readouterr().out == f"{archive.as_posix()}!/docs/plan.txt\n"
    _run("find", "--root", tmp_path, "--inside-archives", "--format", "json")
    assert len(json.loads(capsys.readouterr().out)) == 2

    _run("extract", archive, "--member", "docs/plan.txt", "--to", tmp_path / "out")
    assert names_in(tmp_path / "out") == ["docs/plan.txt"]


def test_a_damaged_archive_is_reported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "broken.zip").write_bytes(b"x")

    assert _run("find", "--root", tmp_path, "--inside-archives") == 1
    assert _run("extract", tmp_path / "broken.zip") == 1

    errors = capsys.readouterr().err
    assert "Damaged archive" in errors
    assert "Traceback" not in errors


def test_extract_reports_what_exists_and_goes_on(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_files(tmp_path, {"in/a.txt": "new", "in/b.txt": "", "out/a.txt": "old"})
    _run("compress", tmp_path / "x.zip", tmp_path / "in", "--root", tmp_path / "in")
    capsys.readouterr()

    status = _run(
        *("extract", tmp_path / "x.zip", "--to", tmp_path / "out"),
        *("--replace", "b", "c"),
    )

    captured = capsys.readouterr()
    assert status == 1
    assert "a.txt" in captured.err
    assert captured.out.splitlines() == [(tmp_path / "out/c.txt").as_posix()]


def test_extract_has_no_dry_run(tmp_path: Path) -> None:
    assert _run("extract", tmp_path / "x.zip", "--dry-run") == 1


def test_compress_with_an_empty_pipe_packs_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    write_files(tmp_path, {"a.txt": ""})
    _pipe(monkeypatch)

    assert _run("compress", tmp_path / "x.zip", "--root", tmp_path) == 1

    assert "Nothing was piped in" in capsys.readouterr().err
    assert names_in(tmp_path) == ["a.txt"]


# Other commands


def test_compare_exits_with_one_when_folders_differ(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_files(tmp_path, {"a/x.txt": "1", "a/y.txt": "", "b/x.txt": "2"})

    assert _run("compare", tmp_path / "b", "--root", tmp_path / "a") == 1
    assert capsys.readouterr().out == "missing: y.txt\ndifferent: x.txt\n"
    assert _run("compare", tmp_path / "a", "--root", tmp_path / "a", "--json") == 0
    assert json.loads(capsys.readouterr().out)["missing"] == []


def test_dedupe_removes_all_but_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_files(tmp_path, {"a.txt": "same", "b.txt": "same"})
    os.utime(tmp_path / "b.txt", (1_600_000_000, 1_600_000_000))

    _run("dedupe", "--root", tmp_path, "--extras")
    assert capsys.readouterr().out.splitlines() == [(tmp_path / "a.txt").as_posix()]
    _run("dedupe", "--root", tmp_path, "--remove", "--keep", "newest")

    assert names_in(tmp_path) == ["a.txt"]


def test_dedupe_against_another_folder(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_files(
        tmp_path, {"phone/1.jpg": "a", "phone/2.jpg": "b", "library/old.jpg": "a"}
    )
    options = ("dedupe", "--root", tmp_path / "phone", "--copies-of")

    _run(*options, tmp_path / "library")
    printed = capsys.readouterr().out.splitlines()
    assert printed == [(tmp_path / "phone/1.jpg").as_posix()]
    _run(*options, tmp_path / "library", "--remove")

    assert names_in(tmp_path) == ["library/old.jpg", "phone/2.jpg"]


def test_a_property_that_no_file_has_is_an_empty_column(
    tmp_path: Path, exiftool: FakeExifTool, capsys: pytest.CaptureFixture[str]
) -> None:
    write_files(tmp_path, {"a.docx": ""})
    options = ("--format", "csv", "--show-property", "Author")

    _run("find", "--root", tmp_path, *options)

    header = capsys.readouterr().out.splitlines()[0]
    assert len(exiftool.runs) == 1
    assert header == "path,size,modified,category,Author"


def test_join_leaves_out_directories(tmp_path: Path) -> None:
    write_files(tmp_path, {"in/a.txt": "a", "in/docs/b.txt": "b"})
    bundle = tmp_path / "bundle.txt"

    _run("join", bundle, "--root", tmp_path / "in", "--ignore-dir", "docs")

    content = bundle.read_text(encoding="utf-8")
    assert "BEGIN FILE: a.txt" in content
    assert "docs/" not in content


def test_strip_reports_a_file_that_is_not_python(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_files(tmp_path, {"a.py": "x = 1  # one\n", "b.py": "def (:\n"})

    status = _run("strip", tmp_path / "a.py", tmp_path / "b.py", "--no-format")

    captured = capsys.readouterr()
    assert status == 1
    assert "b.py" in captured.err
    assert captured.out.splitlines() == [(tmp_path / "a.py").as_posix()]


def test_paths_from_a_pipe_keep_their_spaces(tmp_path: Path) -> None:
    path = tmp_path / "trailing "
    try:
        path.write_text("", encoding="utf-8")
    except OSError:
        pytest.skip("this system has no names that end with a space")
    if not path.exists() or path not in list(tmp_path.iterdir()):
        pytest.skip("this system has no names that end with a space")

    lines = f"{path}\n\n{tmp_path}/a.txt \r\n"

    assert read_input_paths([], io.StringIO(lines)) == [str(path), f"{tmp_path}/a.txt"]


def test_no_input_at_all_is_not_an_empty_pipe() -> None:
    with Path(os.devnull).open(encoding="utf-8") as null_device:
        assert read_input_paths([], null_device) is None


@pytest.mark.parametrize(
    ("platform", "place"),
    [
        ("win32", "state/folder-crawler/changes.json"),
        ("linux", "state/folder-crawler/changes.json"),
        ("darwin", "Library/Application Support/folder-crawler/changes.json"),
    ],
)
def test_the_journal_is_in_the_place_of_the_system(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, platform: str, place: str
) -> None:
    monkeypatch.setattr("sys.platform", platform)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "state"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))

    assert journal_path() == tmp_path / place


@pytest.mark.parametrize("command", ["clean-cache", "remove-empty-dirs", "dedupe"])
def test_cleaning_reports_what_stays(
    sample_tree: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    command: str,
) -> None:
    def refuse(*_args: object, **_kwargs: object) -> None:
        raise PermissionError("access denied")

    for name in ("_cleaning.delete_path", "_transfer.delete_path"):
        monkeypatch.setattr(f"crawler.{name}", refuse)
    monkeypatch.setattr(Path, "rmdir", refuse)
    options = ["--remove"] if command == "dedupe" else []

    assert _run(command, "--root", sample_tree, *options) == 1

    assert "access denied" in capsys.readouterr().err
    assert (sample_tree / "empty/nested").is_dir()


def test_by_name_does_not_delete(tmp_path: Path) -> None:
    assert _run("dedupe", "--root", tmp_path, "--by", "name", "--remove") == 1
