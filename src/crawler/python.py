"""Strip comments and docstrings from Python source code.

Sorting the imports with isort and formatting with Black need the extra `python`:
`pip install folder-crawler[python]`.
"""

from __future__ import annotations

from crawler._python.source import strip_source

__all__ = [
    "strip_source",
]
