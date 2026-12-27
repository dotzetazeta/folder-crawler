"""The README and the pages in docs/: examples run, links lead somewhere, and every
public name and option is in its reference page."""

from __future__ import annotations

import argparse
import ast
import dataclasses
import inspect
import io
import json
import os
import re
import shlex
import shutil
import tokenize
import types
import zipfile
from collections.abc import Callable
from collections.abc import Iterator
from dataclasses import dataclass
from dataclasses import field
from pathlib import Path
from typing import Any

import pytest

import crawler
from conftest import FakeExifTool
from conftest import write_files
from crawler import Crawler
from crawler import archives
from crawler import names
from crawler import python
from crawler import tools
from crawler._cli import main
from crawler._cli.app import build_parser

ROOT = Path(__file__).parent.parent
TABS = {
    "Overview": ROOT / "README.md",
    "Library": ROOT / "docs" / "library.md",
    "Command line": ROOT / "docs" / "command-line.md",
    "Installation": ROOT / "docs" / "installation.md",
    "API reference": ROOT / "docs" / "api-reference.md",
}
PAGES = [*TABS.values(), ROOT / "CONTRIBUTING.md"]

INPUT_FILES = {
    "downloads/report.docx": "report",
    "downloads/c/report.docx": "report",
    "downloads/a/IMG.jpg": "one",
    "downloads/b/IMG.jpg": "two",
    "downloads/b/copy of IMG.jpg": "one",
    "downloads/film.mp4": "film",
    "downloads/invoice.pdf": "%PDF",
    "downloads/setup.exe": "program",
    "downloads/part.tmp": "x",
    "project/src/m.py": '"""Module."""\nx = 1  # one\n',
    "project/src/__pycache__/m.cpython-313.pyc": "x",
    "project/README.md": "# Project\n",
    "project/old.log": "error: disk full\n",
    "backup/README.md": "# Older\n",
    "backup/extra.txt": "x",
    "phone/new.jpg": "new",
    "phone/IMG_7.jpg": "one",
    "library/2023/summer.jpg": "one",
    "scans/b.pdf": "b",
    "scans/a.pdf": "a",
    "logs/app.log": "x",
}


@dataclass
class Section:
    """A heading and its code blocks, as (language, code)."""

    page: Path
    title: str
    blocks: list[tuple[str, str]] = field(default_factory=list)


def _read(page: Path) -> str:
    return page.read_text(encoding="utf-8")


def _sections(page: Path) -> list[Section]:
    found = [Section(page, "top")]
    language: str | None = None
    code: list[str] = []
    for line in _read(page).splitlines():
        fence = line.strip()
        if language is None and fence.startswith("```"):
            language, code = fence[3:], []
        elif language is not None and fence == "```":
            found[-1].blocks.append((language, "\n".join(code)))
            language = None
        elif language is not None:
            code.append(line)
        elif line.startswith("#"):
            found.append(Section(page, line.lstrip("# ")))
    assert language is None, f"{page.name}: a code block does not end"
    return found


def _is_command(line: str) -> bool:
    return line.startswith("crawler ")


def _runs(section: Section) -> bool:
    for language, code in section.blocks:
        if language == "python":
            return True
        if language == "bash" and "\ncrawler " in f"\n{code}":
            return True
    return False


def _examples() -> list[Any]:
    found = []
    for page in PAGES:
        for section in _sections(page):
            if _runs(section):
                found.append(pytest.param(section, id=f"{page.stem}: {section.title}"))
    return found


# The examples run


@pytest.fixture
def inputs(
    tmp_path: Path, exiftool: FakeExifTool, monkeypatch: pytest.MonkeyPatch
) -> Path:
    """Return a folder with everything that the examples name."""
    write_files(tmp_path, INPUT_FILES)
    with zipfile.ZipFile(tmp_path / "downloads" / "good.zip", "w") as zip_file:
        zip_file.writestr("in/one.txt", "1")
    old = 1_600_000_000
    for name in ("project/old.log", "downloads/film.mp4", "scans/b.pdf"):
        os.utime(tmp_path / name, (old, old))
    exiftool.table = {
        "IMG.jpg": {"DateTimeOriginal": "2023:07:04 10:00:00", "Model": "X100"},
        "report.docx": {"Author": "Acme Ltd"},
    }

    def discard(path: str) -> None:
        if Path(path).is_dir():
            shutil.rmtree(path)
        else:
            Path(path).unlink()

    monkeypatch.setattr("crawler._remove.paths.send2trash", discard)
    # Without a pipe, commands such as `compress` take the root.
    terminal = io.StringIO()
    monkeypatch.setattr(terminal, "isatty", lambda: True)
    monkeypatch.setattr("sys.stdin", terminal)
    return tmp_path


def _same(value: object, expected: object, where: str) -> None:
    assert value == expected, f"{where}: {value!r}, but the page says {expected!r}"


class _CheckResults(ast.NodeTransformer):
    """Turns `value  # expected` into `_same(value, expected, line)`."""

    def __init__(self, comments: dict[int, str]) -> None:
        self.comments = comments

    def visit_Expr(self, node: ast.Expr) -> ast.Expr:
        comment = self.comments.get(node.end_lineno or 0, "")
        try:
            expected = ast.parse(comment, mode="eval").body
            ast.literal_eval(expected)
        except (SyntaxError, ValueError):
            return node
        name = ast.Name("_same", ast.Load())
        line = ast.Constant(ast.unparse(node.value))
        node.value = ast.Call(name, [node.value, expected, line], [])
        return ast.fix_missing_locations(node)


def _python_comments(code: str) -> dict[int, str]:
    found = {}
    for token in tokenize.generate_tokens(io.StringIO(code).readline):
        if token.type == tokenize.COMMENT:
            found[token.start[0]] = token.string.lstrip("# ")
    return found


def _run_python(code: str) -> None:
    tree = _CheckResults(_python_comments(code)).visit(ast.parse(code))
    exec(compile(tree, "example", "exec"), {"_same": _same, "__name__": "example"})


@pytest.mark.parametrize("section", _examples())
def test_the_examples_of_a_section_run(
    section: Section,
    inputs: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    for number, (language, code) in enumerate(section.blocks):
        folder = inputs / f"run-{number}"
        folder.mkdir()
        for name in sorted({name.partition("/")[0] for name in INPUT_FILES}):
            shutil.copytree(inputs / name, folder / name)
        monkeypatch.chdir(folder)
        if language == "python":
            _run_python(code)
        elif language == "bash":
            for line in filter(_is_command, code.splitlines()):
                status = main(shlex.split(line, comments=True)[1:])
                assert status == 0, f"{line}: {capsys.readouterr().err}"


@pytest.mark.parametrize("page", PAGES, ids=lambda page: page.stem)
def test_commands_that_need_other_paths_are_valid(page: Path) -> None:
    for section in _sections(page):
        for language, code in section.blocks:
            if language != "powershell":
                continue
            for line in code.splitlines():
                for command in line.split(" | "):
                    build_parser().parse_args(shlex.split(command)[1:])


def test_the_examples_of_the_help_are_valid(
    capsys: pytest.CaptureFixture[str],
) -> None:
    count = 0
    for name in _commands(build_parser()):
        with pytest.raises(SystemExit):
            main([name, "-h"])
        examples = capsys.readouterr().out.partition("examples:\n")[2]
        joined = re.sub(r" \\\n\s+", " ", examples)
        for line in joined.splitlines():
            for command in line.strip().split(" | "):
                build_parser().parse_args(shlex.split(command, comments=True)[1:])
                count += 1
    assert count > 40


# The links lead somewhere


def _prose(page: Path) -> str:
    """Return the page without its code blocks."""
    return re.sub(r"^ *```.*?^ *```$", "", _read(page), flags=re.DOTALL | re.MULTILINE)


def _anchors(page: Path) -> set[str]:
    """Return the anchors GitHub gives the headings of a page."""
    found = set()
    for line in _prose(page).splitlines():
        if line.startswith("#"):
            words = re.sub(r"[^\w\- ]", "", line.lstrip("#").strip().lower())
            found.add(words.replace(" ", "-"))
    return found


@pytest.mark.parametrize("page", PAGES, ids=lambda page: page.stem)
def test_links_lead_to_a_file_and_a_heading(page: Path) -> None:
    for link in re.findall(r"\]\(([^)]+)\)", _prose(page)):
        if link.startswith("https://"):
            continue
        name, _, anchor = link.partition("#")
        target = (page.parent / name).resolve() if name else page
        assert target.is_file(), f"{page.name}: no file for {link}"
        if anchor:
            assert anchor in _anchors(target), f"{page.name}: no heading for {link}"


@pytest.mark.parametrize("page", PAGES, ids=lambda page: page.stem)
def test_every_page_has_the_tabs(page: Path) -> None:
    cells = []
    for title, target in TABS.items():
        if target == page:
            cells.append(f"**{title}**")
            continue
        path = Path(os.path.relpath(target, page.parent)).as_posix()
        cells.append(f"[{title}]({path})")
    assert f"| {' | '.join(cells)} |\n" in _read(page)


def test_the_overview_is_read_in_five_minutes() -> None:
    assert len(_read(TABS["Overview"]).split()) <= 1000


# Every name is in its reference page


def _code_spans(page: Path) -> set[str]:
    return set(re.findall(r"`([^`\n]+)`", _prose(page)))


def _signature(name: str, function: Callable[..., object]) -> str:
    """Return `name(path, names=None, *, grouped=False)`, without the types."""
    plain = []
    for parameter in inspect.signature(function).parameters.values():
        if parameter.name != "self":
            plain.append(parameter.replace(annotation=inspect.Parameter.empty))
    return f"{name}{inspect.Signature(plain)}"


def _public_members(kind: type) -> Iterator[str]:
    for name in vars(kind):
        if not name.startswith("_"):
            yield name
    if dataclasses.is_dataclass(kind):
        for item in dataclasses.fields(kind):
            yield item.name


@pytest.mark.parametrize("module", [crawler, archives, names, python, tools])
def test_every_public_name_is_in_the_reference(module: types.ModuleType) -> None:
    spans = _code_spans(TABS["API reference"])
    for name in module.__all__:
        value = getattr(module, name)
        if inspect.isfunction(value):
            assert _signature(name, value) in spans
        else:
            assert name in spans or f"{name}(*roots, ...)" in spans, name


def test_every_method_is_in_the_reference() -> None:
    spans = _code_spans(TABS["API reference"])
    for name in _public_members(Crawler):
        method = getattr(Crawler, name)
        if name not in ("find", "find_in_archives"):
            assert _signature(name, method) in spans


@pytest.mark.parametrize(
    "method", [Crawler.__init__, Crawler.find, Crawler.find_in_archives]
)
def test_the_option_tables_have_the_defaults(method: Callable[..., object]) -> None:
    title = "Crawler" if method is Crawler.__init__ else "Find"
    text = _prose(TABS["API reference"])
    body = text.partition(f"\n## {title}\n")[2].partition("\n## ")[0]
    rows = re.findall(r"^\| `(\w+)` \| `([^`]+)` \|", body, re.MULTILINE)
    listed = {name: ast.literal_eval(default) for name, default in rows}
    defaults = {}
    for name, parameter in inspect.signature(method).parameters.items():
        if parameter.default is not inspect.Parameter.empty:
            defaults[name] = parameter.default

    if method is Crawler.find_in_archives:
        assert defaults.items() <= listed.items()
    else:
        assert defaults == listed


@pytest.mark.parametrize(
    "kind",
    [
        crawler.ArchivedFile,
        crawler.Comparison,
        crawler.DuplicateGroup,
        crawler.FileInfo,
        crawler.Summary,
        archives.ArchiveMember,
        archives.ExtractionLimits,
    ],
)
def test_every_field_is_in_the_reference(kind: type) -> None:
    named = {re.split(r"[(=]", span)[0] for span in _code_spans(TABS["API reference"])}

    assert set(_public_members(kind)) <= named


def _commands(parser: argparse.ArgumentParser) -> dict[str, argparse.ArgumentParser]:
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            return dict(action.choices)
    return {}


def test_every_command_and_option_is_in_the_command_line_page() -> None:
    text = _read(TABS["Command line"])
    parser = build_parser()
    offered = set(parser._option_string_actions)
    for name, command in _commands(parser).items():
        assert re.search(rf"^crawler {name}\b", text, re.MULTILINE), name
        offered.update(command._option_string_actions)
    named = set(re.findall(r"(?<![\w-])--?[a-z][\w-]*", text))
    assert named <= offered, "the page names options that do not exist"
    assert offered - named <= {"-h", "--help", "--version", "--extensions", "-i"}


def test_the_table_on_the_overview_names_real_things() -> None:
    commands = set(_commands(build_parser()))
    for line in _read(TABS["Overview"]).splitlines():
        for name in re.findall(r"`(\w+)\(\)`", line):
            assert hasattr(Crawler, name) or hasattr(crawler, name), name
        for name in re.findall(r"`crawler ([a-z-]+)", line):
            assert name in commands


def test_the_tables_of_the_changelog_name_real_things() -> None:
    text = _read(ROOT / "CHANGELOG.md").partition("## [1.3.3]")[0]
    rows = re.findall(r"^\| .+ \| (.+) \|$", text, re.MULTILINE)
    assert len(rows) > 20
    offered = json.dumps([str(_option_names()), dir(Crawler), dir(crawler)])
    for row in rows:
        for name in re.findall(r"(?:^|[` ])(--[a-z-]+)", row):
            assert f"'{name}'" in offered, name


def _option_names() -> set[str]:
    found: set[str] = set()
    for command in _commands(build_parser()).values():
        found.update(command._option_string_actions)
    return found
