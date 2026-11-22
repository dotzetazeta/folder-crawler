"""File categories that classify files by extension (python, images, ...)."""

from __future__ import annotations

import os
from collections.abc import Iterable

__all__ = [
    "CATEGORIES",
    "FILE_CATEGORIES",
    "OTHER_CATEGORY",
    "categorize",
    "normalize_extensions",
]

OTHER_CATEGORY = "other"


def _extensions(text: str) -> frozenset[str]:
    return frozenset(text.split())


# Category name to lowercase extensions with a leading dot. An extension belongs
# to exactly one category.
FILE_CATEGORIES: dict[str, frozenset[str]] = {
    "python": _extensions(".py .pyi .pyw .pyx .ipynb"),
    "code": _extensions(
        ".js .jsx .mjs .cjs .ts .tsx .java .kt .scala .go .rs .swift .cs .c .cc .cpp"
        " .h .hpp .rb .php .lua .r .sh .bash .zsh .ps1 .bat .sql .html .htm .css .scss"
    ),
    "data": _extensions(".json .yaml .yml .toml .ini .cfg .xml .sqlite .db .parquet"),
    "documents": _extensions(
        ".pdf .doc .docx .odt .rtf .txt .md .rst .tex .epub .mobi .pages"
    ),
    "spreadsheets": _extensions(".xls .xlsx .xlsm .ods .csv .tsv .numbers"),
    "presentations": _extensions(".ppt .pptx .odp .key"),
    "images": _extensions(
        ".jpg .jpeg .png .gif .bmp .tif .tiff .webp .svg .ico .heic .heif .psd .raw"
        " .cr2 .nef"
    ),
    "audio": _extensions(
        ".mp3 .wav .flac .aac .ogg .oga .opus .m4a .wma .aiff .mid .midi"
    ),
    "video": _extensions(".mp4 .mkv .avi .mov .wmv .flv .webm .m4v .mpg .mpeg .3gp"),
    "archives": _extensions(
        ".zip .tar .gz .tgz .bz2 .tbz2 .xz .txz .7z .rar .zst .lz .lzma .cab .iso"
    ),
    "executables": _extensions(".exe .msi .dmg .pkg .deb .rpm .apk .appimage"),
}

# Every valid category name, including the fallback for unknown extensions.
CATEGORIES: tuple[str, ...] = (*FILE_CATEGORIES, OTHER_CATEGORY)

_CATEGORY_BY_EXTENSION: dict[str, str] = {
    extension: category
    for category, extensions in FILE_CATEGORIES.items()
    for extension in extensions
}


def categorize(path: str) -> str:
    """Return the category of `path` based on its last extension.

    A `.tar.gz` file is an archive because `.gz` is.
    """
    extension = os.path.splitext(path)[1].lower()
    return _CATEGORY_BY_EXTENSION.get(extension, OTHER_CATEGORY)


def normalize_extensions(extensions: Iterable[str] | None) -> frozenset[str] | None:
    """Return lowercase extensions with a leading dot, or `None` when none are given."""
    if not extensions:
        return None

    normalized: set[str] = set()
    for extension in extensions:
        lowered = extension.lower()
        if not lowered.startswith("."):
            lowered = f".{lowered}"
        normalized.add(lowered)
    return frozenset(normalized)
