"""Strip comments and docstrings from Python source code.

Sorting the imports with isort and formatting with Black need the extra `python`:
`pip install folder-crawler[python]`.
"""

from __future__ import annotations

import ast
import io
import re
import tokenize

from crawler._exceptions import MissingPackageError

__all__ = ["strip_source"]

_WITH_DOCSTRING = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
# A docstring can share its line with the next statement: `"""Text."""; x = 1`.
_AFTER_STATEMENT = re.compile(rb"^\s*;\s*")


def strip_source(
    source: str,
    *,
    comments: bool = True,
    docstrings: bool = True,
    sort_imports: bool = True,
    format: bool = True,
) -> str:
    """Return Python `source` without its comments and docstrings, tidied up.

    `comments=False` and `docstrings=False` keep them. `sort_imports` uses isort and
    `format` Black, which come with the extra `python`; without them
    `MissingPackageError` is raised. Raise `SyntaxError` when `source` is not valid
    Python. A first line that names the interpreter (`#!`) stays.
    """
    interpreter_line, stripped = _split_interpreter_line(source)
    try:
        if docstrings:
            stripped = _remove_docstrings(stripped)
        if comments:
            stripped = _remove_comments(stripped)
        ast.parse(stripped)
    except tokenize.TokenError as exc:
        raise SyntaxError(str(exc)) from exc
    if sort_imports:
        stripped = _sort_imports(stripped)
    if format:
        stripped = _format(stripped)
    return f"{interpreter_line}{stripped}"


def _sort_imports(source: str) -> str:
    # Imported here, because loading isort and Black takes longer than all the rest.
    try:
        import isort
    except ImportError as exc:
        raise MissingPackageError(
            _missing("isort", "sort_imports=False", "--no-sort-imports")
        ) from exc
    return isort.code(source, config=isort.Config(profile="black"))


def _format(source: str) -> str:
    try:
        import black
    except ImportError as exc:
        raise MissingPackageError(
            _missing("Black", "format=False", "--no-format")
        ) from exc
    return black.format_str(source, mode=black.Mode())


def _missing(package: str, switch: str, option: str) -> str:
    return (
        f"{package} is not installed; run 'pip install folder-crawler[python]' "
        f"or pass {switch} ({option} on the command line)"
    )


def _remove_comments(source: str) -> str:
    """Remove `#` comments, and the lines that held nothing else."""
    lines = source.split("\n")
    emptied: set[int] = set()
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type != tokenize.COMMENT:
            continue
        row, column = token.start
        lines[row - 1] = lines[row - 1][:column].rstrip()
        if not lines[row - 1]:
            emptied.add(row - 1)
    kept = [line for index, line in enumerate(lines) if index not in emptied]
    return "\n".join(kept)


def _remove_docstrings(source: str) -> str:
    """Remove the docstrings of the module, its classes and its functions."""
    # The columns of the syntax tree count UTF-8 bytes.
    lines = source.encode().split(b"\n")
    for docstring, substitute in _find_docstrings(ast.parse(source)):
        first = docstring.lineno - 1
        last = (docstring.end_lineno or docstring.lineno) - 1
        before = lines[first][: docstring.col_offset]
        after = lines[last][docstring.end_col_offset :]
        if not substitute:
            after = _AFTER_STATEMENT.sub(b"", after)
        line = (before + substitute + after).rstrip()
        lines[first : last + 1] = [line] if line else []
    return b"\n".join(lines).decode()


def _find_docstrings(tree: ast.Module) -> list[tuple[ast.stmt, bytes]]:
    """Return each docstring with what must take its place, the last one first."""
    found: list[tuple[ast.stmt, bytes]] = []
    for node in ast.walk(tree):
        if not isinstance(node, _WITH_DOCSTRING):
            continue
        if not node.body or not _is_docstring(node.body[0]):
            continue
        # A function or class needs at least one statement.
        is_alone = len(node.body) == 1 and not isinstance(node, ast.Module)
        found.append((node.body[0], b"pass" if is_alone else b""))
    found.sort(key=lambda item: item[0].lineno, reverse=True)
    return found


def _split_interpreter_line(source: str) -> tuple[str, str]:
    """Split off a first line such as `#!/usr/bin/env python`, which is no comment."""
    if not source.startswith("#!"):
        return "", source
    line, _, rest = source.partition("\n")
    return f"{line}\n", rest


def _is_docstring(statement: ast.stmt) -> bool:
    if not isinstance(statement, ast.Expr):
        return False
    value = statement.value
    return isinstance(value, ast.Constant) and isinstance(value.value, str)
