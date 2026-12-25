"""File names: valid on every platform, unique in a folder, slugs and name cases.

`safe_filename` repairs a name so that Windows, macOS and Linux all accept it.
`slugify` turns text into lowercase words joined by hyphens, transliterating
accented Latin letters (including Turkish, German and Nordic ones) to ASCII and
keeping letters of other scripts as they are. `UniqueNames` numbers names that are
taken, and `convert_case` turns names into snake_case, camelCase or PascalCase.
"""

from __future__ import annotations

from crawler._common.names import WINDOWS_RESERVED_NAMES
from crawler._common.names import NameCase
from crawler._common.names import UniqueNames
from crawler._common.names import convert_case
from crawler._common.names import safe_filename
from crawler._common.names import slugify
from crawler._common.names import split_extension

__all__ = [
    "WINDOWS_RESERVED_NAMES",
    "NameCase",
    "UniqueNames",
    "convert_case",
    "safe_filename",
    "slugify",
    "split_extension",
]
