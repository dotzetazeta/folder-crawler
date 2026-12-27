"""Default directory and file name patterns shared by the crawler."""

from __future__ import annotations

__all__ = [
    "DEFAULT_BUNDLE_EXTRA_FILES",
    "DEFAULT_CACHE_DIR_PATTERNS",
    "DEFAULT_CACHE_FILE_PATTERNS",
    "DEFAULT_IGNORE_DIRS",
    "ENVIRONMENT_MARKERS",
    "PROTECTED_DIR_NAMES",
]

# An opt-in preset for `Crawler(ignore_dirs=...)`. Scans skip nothing unless they
# are given a list like this one.
DEFAULT_IGNORE_DIRS: tuple[str, ...] = (
    ".git",
    ".hg",
    ".svn",
    "node_modules",
    "venv",
    ".venv",
    "env",
    ".tox",
    ".nox",
    ".idea",
    ".vscode",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "dist",
    "build",
)

# Cache directories that tools rebuild on their own. Anything that may hold an
# environment or installed package metadata (`.tox`, `.nox`, `*.egg-info`, a
# generic `.cache`) is deliberately left out, because deleting it can break an
# environment.
DEFAULT_CACHE_DIR_PATTERNS: tuple[str, ...] = (
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".pytype",
    ".ipynb_checkpoints",
)

DEFAULT_CACHE_FILE_PATTERNS: tuple[str, ...] = (
    "*.pyc",
    "*.pyo",
    ".DS_Store",
    "Thumbs.db",
)

# Files that describe a project, bundled by `Crawler.join` whatever their extension.
DEFAULT_BUNDLE_EXTRA_FILES: tuple[str, ...] = (
    "pyproject.toml",
    "setup.py",
    "setup.cfg",
    "requirements.txt",
    "README.md",
)

# Directories that bulk changes (cache cleaning, empty directory removal,
# duplicate removal, source stripping, bundling) never enter, wherever they are.
PROTECTED_DIR_NAMES: frozenset[str] = frozenset(
    {".git", ".hg", ".svn", "site-packages", "dist-packages"}
)

# A directory that holds one of these entries is a Python environment (venv,
# virtualenv, uv, conda) and is protected like the names above.
ENVIRONMENT_MARKERS: tuple[str, ...] = ("pyvenv.cfg", "conda-meta")
