# Contributing

| [Overview](README.md) | [Library](docs/library.md) | [Command line](docs/command-line.md) | [Installation](docs/installation.md) | [API reference](docs/api-reference.md) |
|---|---|---|---|---|

## Set up

```bash
git clone https://github.com/dotzetazeta/folder-crawler.git
cd folder-crawler
pip install -e ".[dev,deflate64]"
```

Tests that need [ExifTool](docs/installation.md#exiftool) are skipped without it.

## Check a change

```bash
black src tests
isort src tests
ruff check src tests
mypy src tests
pytest
pytest --cov=src/crawler --cov-report=term-missing --cov-report=html
```

1. Run these before you open a pull request. CI runs them on Windows, Linux and macOS.
2. Add a test for what you change.
3. Write it in `CHANGELOG.md` under *Unreleased*.
4. Change the pages in `docs/` in the same commit. `tests/test_docs.py` runs every example in them,
   follows every link, and looks for every public name and option.

## Find your way in the code

All paths are in `src/crawler`. Names without an underscore are public.

**Start with `_crawler.py`.** Each method of `Crawler` checks its arguments and leads to one of the folders
below.

Each task has a folder:

| Folder | What it does | Open first |
|---|---|---|
| `_cli/` | the command line | `app.py` |
| `_find/` | find files by name, size, date, content and properties, also in archives | `search.py` |
| `_move/` | move, copy and rename without losing a file | `transfer.py` |
| `_remove/` | delete files, caches and empty folders | `paths.py` |
| `_pack/` | compress and extract, join and split | `compression.py` |
| `_compare/` | duplicates, and how two folders differ | `duplicates.py` |
| `_report/` | `stats` and `tree` | `summary.py` |
| `_python/` | strip comments and docstrings | `strip.py` |

The tasks are built on these:

| Folder | What it does | Open first |
|---|---|---|
| `_archives/` | read the files in an archive | `reader.py` |
| `_scan/` | walk through folders, what is protected, sorting | `walk.py` |
| `_common/` | checks of arguments, paths, names, sizes, progress | `inputs.py` |

The `__init__.py` of a folder names every file in it. `archives.py`, `names.py`, `python.py` and `tools.py`
hold no code of their own: they list what other programs may import.

A folder uses only the folders below it, in this order from top to bottom:

```text
_cli
_crawler.py
_find   _move   _pack   _compare   _report   _python
_remove
_archives
_scan
_common
```

`tests/test_structure.py` checks this order, and that a new file goes into a folder. The tests have the same
folders as the code.

[maildepot](https://github.com/dotzetazeta/maildepot) imports some names from the package itself.
`tests/test_public_names.py` lists them; they must stay.

## Release

1. Set the version in `src/crawler/_version.py`, and the date in `CHANGELOG.md`.
2. Publish a GitHub release with the tag `vX.Y.Z`. The workflow `publish.yml` uploads it to PyPI.
