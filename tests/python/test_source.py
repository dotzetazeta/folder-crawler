from __future__ import annotations

import builtins

import pytest

from crawler import MissingPackageError
from crawler.python import strip_source

SOURCE = '''"""Module docstring."""
import sys
import os


def main():
    """Function docstring."""
    return os.sep  # trailing comment
'''


def test_strip_source_removes_comments_and_docstrings() -> None:
    stripped = strip_source(SOURCE)

    assert '"""' not in stripped
    assert "#" not in stripped
    assert stripped.index("import os") < stripped.index("import sys")


def test_strip_source_can_keep_docstrings() -> None:
    stripped = strip_source(SOURCE, docstrings=False, sort_imports=False)

    assert '"""Function docstring."""' in stripped
    assert "# trailing comment" not in stripped


def test_strip_source_keeps_a_body_for_docstring_only_functions() -> None:
    stripped = strip_source('def f():\n    """Only a docstring."""\n')

    assert stripped == "def f():\n    pass\n"


def test_strip_source_rejects_invalid_python() -> None:
    with pytest.raises(SyntaxError):
        strip_source("def broken(:\n")


def test_docstrings_of_classes_and_async_functions_are_removed() -> None:
    source = (
        "class A:\n"
        '    """Class doc."""\n'
        "    x = 1\n"
        "\n"
        "async def f():\n"
        '    """Function doc."""\n'
        "    return 1\n"
    )

    stripped = strip_source(source, format=False, sort_imports=False)

    assert "doc" not in stripped
    assert "async def f" in stripped


def test_comments_stay_when_only_docstrings_go() -> None:
    stripped = strip_source(SOURCE, comments=False, sort_imports=False)

    assert "# trailing comment" in stripped
    assert '"""' not in stripped


def test_the_rest_of_the_file_keeps_its_layout() -> None:
    source = (
        "#!/usr/bin/env python\n"
        "# License\n"
        "x = {  'a': 1,   # one\n"
        "  }\n"
        "text = '# no comment'\n"
    )

    stripped = strip_source(source, sort_imports=False, format=False)

    assert stripped == (
        "#!/usr/bin/env python\nx = {  'a': 1,\n  }\ntext = '# no comment'\n"
    )


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ('"""Doc."""; x = 1\n', "x = 1\n"),
        ('class A: """Doc."""\n', "class A: pass\n"),
        ('def f():\n    """Ağaç."""; return 1\n', "def f():\n    return 1\n"),
        ('def f():\n    """A\n    B"""\n    return 1\n', "def f():\n    return 1\n"),
    ],
)
def test_docstrings_in_odd_places(source: str, expected: str) -> None:
    assert strip_source(source, sort_imports=False, format=False) == expected


@pytest.mark.parametrize(
    ("package", "switch"), [("isort", "sort_imports=False"), ("black", "format=False")]
)
def test_a_missing_formatter_names_the_extra(
    package: str, switch: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_import = builtins.__import__

    def without_package(name: str, *args: object, **kwargs: object) -> object:
        if name == package:
            raise ImportError(name)
        return real_import(name, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(builtins, "__import__", without_package)

    with pytest.raises(
        MissingPackageError, match=r"folder-crawler\[python\]"
    ) as caught:
        strip_source(SOURCE)

    assert switch in str(caught.value)
