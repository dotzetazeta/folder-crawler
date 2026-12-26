# API reference

| [Overview](../README.md) | [Library](library.md) | [Command line](command-line.md) | [Installation](installation.md) | **API reference** |
|---|---|---|---|---|

- **Crawler:** [settings](#crawler) · [find](#find) · [change files](#change-files) · [look](#look) ·
  [Python and text](#python-and-text)
- **Functions:** [compress, extract, read_properties](#functions)
- **Results:** [objects](#results) · [errors](#errors)
- **For other programs:** [helper modules](#helper-modules)

Files can be `str` or `Path`. Results are `str` with `/`. Where several files or names are expected, pass a list;
for names, one string is enough.

## Crawler

`Crawler(*roots, ...)`: without a root, the current folder.

| Option | Default | Meaning |
|---|---|---|
| `recursive` | `True` | also the folders below |
| `ignore_dirs` | `()` | names of folders to leave out; `DEFAULT_IGNORE_DIRS` has the usual ones |
| `follow_symlinks` | `False` | enter linked folders |
| `sort_by` | `"name"` | `"name"`, `"type"`, `"date"` or `"size"` |
| `sort_order` | `"asc"` | `"asc"` or `"desc"` |
| `show_progress` | `False` | draw a progress meter |

| Attribute | Meaning |
|---|---|
| `roots` | the folders, as full paths |
| `last_change` | old and new paths of the last move or rename, which `undo()` takes back |

## Find

`find(pattern=None, *, ...)` returns a list of paths, and `find_in_archives(pattern=None, *, ...)` a list of
`ArchivedFile`.

| Option | Default | Meaning |
|---|---|---|
| `pattern` | `None` | file name pattern such as `"*.pdf"`; with a `/`, compared with the end of the path |
| `name` | `None` | a part of the file name |
| `extensions` | `None` | one or more extensions, with or without the dot |
| `category` | `None` | one or more categories |
| `regex` | `None` | regular expression, searched in the whole path |
| `ignore_case` | `False` | for `pattern` and `regex`; the others never tell upper from lower case |
| `min_size` | `None` | bytes, or text such as `"10 MB"` |
| `max_size` | `None` | the same |
| `modified_after` | `None` | `date`, `datetime` or `"YYYY-MM-DD"`; the day is included |
| `modified_before` | `None` | the same |
| `contains` | `None` | text in the file; not in `find_in_archives()` |
| `properties` | `None` | property names and patterns, `{"Author": "*Acme*"}`; not in `find_in_archives()` |
| `write_to` | `None` | also writes the paths to this file; not in `find_in_archives()` |

| Method | Returns | Does |
|---|---|---|
| `scan()` | list of paths | reads the folders again |
| `iter_paths(*, include_dirs=False)` | iterator of paths | walks through the folders without keeping a list |
| `file_info(files=None, *, properties=())` | list of `FileInfo` | size, date, category and properties |
| `group_by_category()` | dict of lists | files by category |
| `find_duplicates(by='content')` | list of `DuplicateGroup` | `by` is `"content"` or `"name"` |
| `find_copies_of(folder)` | list of paths | files whose content is also in `folder` |

## Change files

All take `dry_run=True`, raise `IncompleteError` when some files fail, and keep the list of files up to date.

| Method | Returns | Does |
|---|---|---|
| `move(files, destination, *, subfolder='', if_exists='error', dry_run=False)` | dict, old to new path | moves into a folder |
| `copy(files, destination, *, subfolder='', if_exists='error', dry_run=False)` | dict, old to new path | copies into a folder |
| `rename(files, name, *, if_exists='error', dry_run=False)` | dict, old to new path | `name` is a pattern or a function |
| `rename_case(files, case, *, if_exists='error', dry_run=False)` | dict, old to new path | `case` is `"snake"`, `"camel"` or `"pascal"` |
| `undo(*, dry_run=False)` | dict, old to new path | takes back the last move or rename |
| `remove(files, *, to_trash=False, dry_run=False)` | list of paths | deletes files and folders |
| `remove_duplicates(*, keep='oldest', to_trash=False, dry_run=False)` | list of paths | `keep` is `"oldest"`, `"newest"`, `"first"` or `"last"` |
| `clean_cache(*, dir_patterns=('__pycache__', '.pytest_cache', '.mypy_cache', '.ruff_cache', '.pytype', '.ipynb_checkpoints'), file_patterns=('*.pyc', '*.pyo', '.DS_Store', 'Thumbs.db'), dry_run=False)` | list of paths | deletes caches and junk files |
| `remove_empty_dirs(*, dry_run=False)` | list of paths | deletes empty folders |
| `compress(files, archive, *, if_exists='error', remove_originals=False, dry_run=False)` | path of the archive | packs files, named below the root |

- `if_exists`: `"error"`, `"skip"`, `"overwrite"` or `"rename"`; for archives without `"skip"`.
- Patterns for `subfolder` and `name`: `{name}`, `{extension}`, `{number}`, `{folder}`, `{category}`,
  `{modified}`, `{taken}`. A format can follow a colon: `{number:03}`, `{modified:%Y-%m}`.

## Look

| Method | Returns | Does |
|---|---|---|
| `stats()` | `Summary` | counts files and sizes |
| `tree(*, max_depth=None, show_hidden=True, show_size=False, write_to=None)` | text | draws the folder |
| `compare(other)` | `Comparison` | compares with another folder by place and content |

## Python and text

| Method | Returns | Does |
|---|---|---|
| `strip(files=None, *, comments=True, docstrings=True, sort_imports=True, format=True, backup_suffix='.bak', dry_run=False)` | list of paths | removes comments and docstrings from Python files |
| `join(output_file, *, extensions=None, extra_files=('pyproject.toml', 'setup.py', 'setup.cfg', 'requirements.txt', 'README.md'), ignore_dirs=())` | path of the bundle | puts all text files into one |
| `split(bundle_file, destination, *, if_exists='error')` | list of paths | rebuilds the files of a bundle; needs no crawler |

## Functions

| Function | Returns | Does |
|---|---|---|
| `compress(files, archive, *, root=None, if_exists='error', remove_originals=False, dry_run=False, show_progress=False)` | path of the archive | packs files and folders |
| `extract(archive, destination=None, *, members=None, if_exists='error', max_size=None, limits=True, show_progress=False)` | list of paths | unpacks an archive |
| `read_properties(files, names=(), *, show_progress=False)` | dict of dicts, by path | reads properties with ExifTool |

`limits` can also be `ExtractionLimits` from `crawler.archives`.

## Results

| Class | Fields |
|---|---|
| `FileInfo` | `path`, `size`, `modified`, `category`, `properties` |
| `ArchivedFile` | `archive`, `name`, `size` (`None` in a `.gz` file), `modified` |
| `DuplicateGroup` | `key`, `size` (`None` by name), `files`, `wasted` in bytes; `extras(keep='oldest')` returns the files that can go |
| `Comparison` | `missing`, `extra`, `different`, `is_same` |
| `Summary` | `roots`, `file_count`, `total_size`, `total_size_human`, `by_extension`, `by_category`; each entry has `count` and `size`; `to_dict()` for JSON |

`DEFAULT_IGNORE_DIRS` is a tuple of folder names for `ignore_dirs`, and `__version__` the version.

## Errors

| Error | Raised when |
|---|---|
| `CrawlerError` | base class of all below |
| `IncompleteError` | some files failed; `action`, `done`, `failed` |
| `DamagedArchiveError` | an archive is cut off, corrupt or not what its name says |
| `UnsupportedArchiveError` | the name of an archive has none of the known extensions, or a `.7z` file is encrypted or should be written |
| `ExtractionLimitError` | an archive unpacks to more than the limits allow |
| `UnsafePathError` | a file in an archive or bundle would land outside the destination |
| `BundleFormatError` | the markers in a bundle do not fit together |
| `ExifToolError` | ExifTool is missing or failed |
| `MissingPackageError` | Black or isort is not installed |

A wrong argument raises `ValueError` or `TypeError`, a missing folder `FileNotFoundError`, and a taken name
`FileExistsError`.

## Helper modules

These do not need a `Crawler`. Most programs will not use them.

### crawler.archives

| Name | Does |
|---|---|
| `iter_archive_members(archive, *, name=None, limits=None, only=None)` | yields each `ArchiveMember` with a stream of its bytes, or with `None` when Python cannot unpack it; `limits=None` means the default limits; `only` holds the names to yield, and a `.7z` file is unpacked no further than they need |
| `archive_format(path)` | the `ArchiveFormat` that a name asks for: `"zip"`, `"tar.gz"`, `"gz"` or `"7z"` |
| `is_archive_name(name)` | whether `iter_archive_members()` can read a file of this name; `.7z` only counts when py7zr is installed |
| `ArchiveMember` | `name`, `size`, `mtime`, `compressed_size`, `readable`, `reason` |
| `ExtractionLimits` | `max_total_bytes`, `max_members`, `max_ratio`, `ratio_floor_bytes` |
| `DEFAULT_EXTRACTION_LIMITS`, `NO_EXTRACTION_LIMITS` | the two usual limits |
| `ExtractionBudget`, `LimitedReader`, `BinaryReader` | hold a stream of your own to the limits |

`iter_archive_members()` raises Python's own errors for a damaged archive, such as `zipfile.BadZipFile`.
For a `.7z` file it raises `DamagedArchiveError`, and `MissingPackageError` without the [extra `7z`](installation.md#extras).

### crawler.names

| Name | Does |
|---|---|
| `safe_filename(name, *, max_length=200, replacement='_')` | a name that is valid on every system |
| `slugify(text, *, separator='-')` | lower-case words joined by `separator` |
| `split_extension(name)` | stem and extension, with `.tar.gz` in one piece |
| `convert_case(text, case)` | text in a `NameCase`: `"snake"`, `"camel"` or `"pascal"` |
| `UniqueNames` | `UniqueNames(folder).reserve(name)` gives a free name, such as `mail-01.pst` |
| `WINDOWS_RESERVED_NAMES` | names such as `con` and `nul` |

### crawler.python

| Name | Does |
|---|---|
| `strip_source(source, *, comments=True, docstrings=True, sort_imports=True, format=True)` | Python source without comments and docstrings |

### crawler.tools

| Name | Does |
|---|---|
| `atomic_path(target)` | context manager: write to a temporary path, which replaces `target` when all went well |
| `categorize(path)` | the category of a file name |
| `CATEGORIES`, `FILE_CATEGORIES` | the category names, and the extensions of each |
| `hash_file(path, chunk_size=1048576)` | BLAKE2b digest of a file |
| `HEAD_HASH_BYTES` | how much of a file the search for duplicates compares first |
| `human_size(num_bytes)` | text such as `3.2 MB` |
| `parse_size(value, *, argument='size')` | bytes in a text such as `"10 MB"` |
| `iter_paths(start, *, recursive=True, ignore_dirs=(), follow_symlinks=False, include_dirs=False)` | walks through a folder |
| `normalize_path(path)` | a full path with `/` |
| `ProgressMeter` | `ProgressMeter(description, total=None)`: a meter on one terminal line, with `track(items)`, `advance()` and `close()` |
