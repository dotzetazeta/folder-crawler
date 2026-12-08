from __future__ import annotations

import pytest

from crawler import StripOptions
from crawler import strip_source
from crawler._python_source import SOURCE_ERRORS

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
    options = StripOptions(strip_docstrings=False, run_isort=False)

    stripped = strip_source(SOURCE, options)

    assert '"""Function docstring."""' in stripped
    assert "# trailing comment" not in stripped


def test_strip_source_keeps_a_body_for_docstring_only_functions() -> None:
    stripped = strip_source('def f():\n    """Only a docstring."""\n')

    assert stripped == "def f():\n    pass\n"


def test_strip_source_rejects_invalid_python() -> None:
    with pytest.raises(SOURCE_ERRORS):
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
    options = StripOptions(run_black=False, run_isort=False)

    stripped = strip_source(source, options)

    assert "doc" not in stripped
    assert "async def f" in stripped
