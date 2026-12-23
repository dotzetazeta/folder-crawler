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
```

1. Run these before you open a pull request. CI runs them on Windows, Linux and macOS.
2. Add a test for what you change.
3. Write it in `CHANGELOG.md` under *Unreleased*.
4. Change the pages in `docs/` in the same commit. `tests/test_docs.py` runs every example in them,
   follows every link, and looks for every public name and option.

## Find your way in the code

All paths are in `src/crawler`. Modules without an underscore are public.

| Path | What it does |
|---|---|
| `_crawler.py` | the class `Crawler`: checks its arguments and calls the modules below |
| `_cli/` | the command line: `app.py` starts it, `chain.py` runs steps one after another, `journal.py` remembers moves for `crawler undo` |
| `_scanning.py`, `_sorting.py` | walk through folders, sort paths |
| `_search.py`, `_content.py`, `_properties.py` | the criteria of `find()`, text in files, ExifTool |
| `_transfer.py`, `_patterns.py` | move, copy, rename and delete without losing a file; names such as `{taken:%Y}` |
| `_compression.py`, `_member_writer.py`, `_archive_search.py`, `_zip_members.py` | write, unpack and search archives |
| `_duplicates.py`, `_comparison.py`, `_hashing.py` | files with the same content |
| `_cleaning.py`, `_protection.py` | caches and empty folders; what is never cleaned |
| `_stripping.py`, `_bundle.py` | Python files, bundles of text files |
| `archives.py`, `names.py`, `python.py`, `tools.py` | helpers that other programs use too |

[maildepot](https://github.com/dotzetazeta/maildepot) imports some names from the package itself.
`tests/test_public_names.py` lists them; they must stay.

## Release

1. Set the version in `src/crawler/_version.py`, and the date in `CHANGELOG.md`.
2. Publish a GitHub release with the tag `vX.Y.Z`. The workflow `publish.yml` uploads it to PyPI.
