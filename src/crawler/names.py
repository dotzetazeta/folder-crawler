"""File names: valid on every platform, unique in a folder, slugs and name cases.

`safe_filename` repairs a name so that Windows, macOS and Linux all accept it.
`slugify` turns text into lowercase words joined by hyphens, transliterating
accented Latin letters (including Turkish, German and Nordic ones) to ASCII and
keeping letters of other scripts as they are. `UniqueNames` numbers names that are
taken, and `convert_case` turns names into snake_case, camelCase or PascalCase.
"""

from __future__ import annotations

import os
import re
import unicodedata
from pathlib import Path
from typing import Literal
from typing import get_args

__all__ = [
    "WINDOWS_RESERVED_NAMES",
    "NameCase",
    "UniqueNames",
    "convert_case",
    "safe_filename",
    "slugify",
    "split_extension",
]

NameCase = Literal["snake", "camel", "pascal"]

_WORD_SEPARATORS = re.compile(r"[_\-\s]+")
# An acronym followed by a capitalized word, as in "HTTPResponse".
_ACRONYM_BOUNDARY = re.compile(r"([A-Z]+)([A-Z][a-z])")
# A lowercase letter or digit followed by an uppercase letter, as in "userId".
_CAMEL_BOUNDARY = re.compile(r"([a-z0-9])([A-Z])")

WINDOWS_RESERVED_NAMES: frozenset[str] = frozenset(
    {
        "con",
        "prn",
        "aux",
        "nul",
        "com1",
        "com2",
        "com3",
        "com4",
        "com5",
        "com6",
        "com7",
        "com8",
        "com9",
        "lpt1",
        "lpt2",
        "lpt3",
        "lpt4",
        "lpt5",
        "lpt6",
        "lpt7",
        "lpt8",
        "lpt9",
    }
)

# Characters Windows refuses in file names, plus the ASCII control characters.
_FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_WHITESPACE = re.compile(r"\s+")
_SLUG_SEPARATORS = re.compile(r"[^\w]+|_+")
# Letters that Unicode decomposition does not reduce to ASCII.
_TRANSLITERATIONS: dict[str, str] = {
    "\u0131": "i",  # dotless i
    "ß": "ss",
    "æ": "ae",
    "Æ": "ae",
    "ø": "o",
    "Ø": "o",
    "œ": "oe",
    "Œ": "oe",
    "ł": "l",
    "Ł": "l",
    "đ": "d",
    "Đ": "d",
    "ð": "d",
    "þ": "th",
}
# Extensions made of two parts that must stay together.
_DOUBLE_EXTENSIONS = (".tar.gz", ".tar.bz2", ".tar.xz")
_MAX_EXTENSION_LENGTH = 10
# `name-01.txt` up to `name-9999.txt`; past that something is badly wrong.
_MAX_UNIQUE_NUMBER = 9999


def split_extension(name: str) -> tuple[str, str]:
    """Split `name` into its stem and extension, keeping `.tar.gz` together.

    A leading dot does not start an extension (`.env` has none), and a suffix
    longer than ten characters or containing a space is not an extension.
    """
    lowered = name.lower()
    for double in _DOUBLE_EXTENSIONS:
        if lowered.endswith(double) and len(name) > len(double):
            return name[: -len(double)], name[-len(double) :]

    dot = name.rfind(".")
    if dot <= 0:
        return name, ""
    extension = name[dot:]
    if len(extension) > _MAX_EXTENSION_LENGTH or " " in extension:
        return name, ""
    return name[:dot], extension


class UniqueNames:
    """Hand out file names that are free in one directory, numbering clashes.

    `reserve("mail.pst")` returns `mail.pst` when it is free, else the first free
    one of `mail-01.pst`, `mail-02.pst` and so on. Names already in the directory
    and names handed out earlier both count as taken, so a dry run plans the
    same names as a real run. Names are compared without regard to case, as on
    Windows and macOS, and the disk is checked again for every candidate.
    """

    def __init__(self, directory: str) -> None:
        self.directory = directory
        self._taken: set[str] = set()
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    self._taken.add(entry.name.casefold())
        except FileNotFoundError:
            pass

    def reserve(self, name: str) -> str:
        """Return `name`, or its first free `stem-NN.ext` form, and mark it taken."""
        stem, extension = split_extension(name)
        candidate = name
        number = 0
        while self._is_taken(candidate):
            number += 1
            if number > _MAX_UNIQUE_NUMBER:
                raise FileExistsError(
                    f"No free name left for {name} in {self.directory}"
                )
            candidate = f"{stem}-{number:02d}{extension}"
        self._taken.add(candidate.casefold())
        return candidate

    def _is_taken(self, name: str) -> bool:
        if name.casefold() in self._taken:
            return True
        return os.path.lexists(Path(self.directory) / name)


def safe_filename(name: str, *, max_length: int = 200, replacement: str = "_") -> str:
    """Return `name` changed as little as needed to be valid on every platform.

    Characters Windows forbids are replaced with `replacement`, whitespace runs
    become one space, trailing dots and spaces are removed, Windows device names
    such as `CON` get a trailing underscore, and the stem is shortened so that
    the whole name fits in `max_length` characters. The extension is kept. An
    empty result becomes `"_"`.
    """
    normalized = unicodedata.normalize("NFC", name)
    cleaned = _FORBIDDEN.sub(replacement, normalized)
    cleaned = _WHITESPACE.sub(" ", cleaned).strip().rstrip(". ")
    if not cleaned:
        return "_"

    stem, extension = split_extension(cleaned)
    if stem.lower() in WINDOWS_RESERVED_NAMES:
        stem = f"{stem}_"
    room = max(1, max_length - len(extension))
    if len(stem) > room:
        stem = stem[:room].rstrip(". ")
    if not stem:
        stem = "_"
    return f"{stem}{extension}"


def slugify(text: str, *, separator: str = "-") -> str:
    """Return `text` as lowercase words joined by `separator`.

    Accented Latin letters become plain ASCII (`Şirket Raporu` -> `sirket-raporu`),
    letters of other scripts are kept, and every run of other characters becomes
    one separator. An empty result becomes `""`.
    """
    transliterated = _transliterate(text)
    words = _SLUG_SEPARATORS.split(transliterated.lower())
    kept: list[str] = []
    for word in words:
        if word:
            kept.append(word)
    return separator.join(kept)


def convert_case(text: str, case: NameCase) -> str:
    """Return `text` in the `"snake"`, `"camel"` or `"pascal"` case."""
    if case not in get_args(NameCase):
        raise ValueError(f"case must be one of {get_args(NameCase)}, got {case!r}")

    leading, _, trailing = _split_edges(text)
    words = _split_words(text)
    if not words:
        return text

    if case == "snake":
        joined = "_".join(words)
    else:
        capitalized = [word.capitalize() for word in words]
        if case == "camel":
            capitalized[0] = words[0]
        joined = "".join(capitalized)
    return f"{leading}{joined}{trailing}"


def _transliterate(text: str) -> str:
    replaced: list[str] = []
    for character in text:
        replaced.append(_TRANSLITERATIONS.get(character, character))
    decomposed = unicodedata.normalize("NFKD", "".join(replaced))
    letters: list[str] = []
    for character in decomposed:
        if not unicodedata.combining(character):
            letters.append(character)
    return unicodedata.normalize("NFC", "".join(letters))


def _split_words(text: str) -> list[str]:
    """Return the lowercase words of `text`, ignoring edge underscores."""
    _, core, _ = _split_edges(text)
    spaced = _ACRONYM_BOUNDARY.sub(r"\1 \2", core)
    spaced = _CAMEL_BOUNDARY.sub(r"\1 \2", spaced)
    return [word.lower() for word in _WORD_SEPARATORS.split(spaced) if word]


def _split_edges(text: str) -> tuple[str, str, str]:
    """Return the leading underscores, the core and the trailing underscores."""
    core = text.strip("_")
    if not core:
        return text, "", ""
    leading = text[: len(text) - len(text.lstrip("_"))]
    trailing = text[len(text.rstrip("_")) :]
    return leading, core, trailing
