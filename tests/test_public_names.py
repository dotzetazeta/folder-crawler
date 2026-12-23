from __future__ import annotations

import subprocess
import sys

import crawler

# Names that maildepot 1.1 imports from `crawler`. Its published versions accept every
# newer folder-crawler, so removing one of them breaks those installations.
MAILDEPOT_NAMES = (
    "CrawlerError",
    "DEFAULT_EXTRACTION_LIMITS",
    "ExtractionLimits",
    "HEAD_HASH_BYTES",
    "ProgressMeter",
    "UniqueNames",
    "atomic_path",
    "human_size",
    "is_archive_name",
    "iter_archive_members",
    "iter_paths",
    "normalize_path",
    "safe_filename",
)


def test_the_names_maildepot_needs_stay() -> None:
    missing = [name for name in MAILDEPOT_NAMES if not hasattr(crawler, name)]

    assert missing == []


def test_every_public_name_exists() -> None:
    missing = [name for name in crawler.__all__ if not hasattr(crawler, name)]

    assert missing == []


def test_importing_the_package_loads_no_formatter() -> None:
    # Black and isort take longer to load than all the rest, and are optional.
    code = "import crawler, sys; print('black' in sys.modules, 'isort' in sys.modules)"

    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )

    assert result.stdout.split() == ["False", "False"]
