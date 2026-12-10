# Crawler

[![CI](https://github.com/dotzetazeta/folder-crawler/actions/workflows/ci.yml/badge.svg)](https://github.com/dotzetazeta/folder-crawler/actions/workflows/ci.yml)
[![PyPI version](https://img.shields.io/pypi/v/folder-crawler.svg)](https://pypi.org/project/folder-crawler/)
[![Python versions](https://img.shields.io/pypi/pyversions/folder-crawler.svg)](https://pypi.org/project/folder-crawler/)
[![Downloads](https://img.shields.io/pypi/dm/folder-crawler.svg)](https://pypistats.org/packages/folder-crawler?cacheSeconds=86400)
[![Codecov](https://codecov.io/gh/dotzetazeta/folder-crawler/branch/master/graph/badge.svg)](https://codecov.io/gh/dotzetazeta/folder-crawler)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/dotzetazeta/folder-crawler/badge)](https://scorecard.dev/viewer/?uri=github.com/dotzetazeta/folder-crawler)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](https://github.com/dotzetazeta/folder-crawler/blob/master/LICENSE)

Fast, low-memory file crawler for local disks. It scans a directory once, then lets you
search, categorize, deduplicate, move, copy, rename, clean, compress and bundle the
files it found.

Use it as a Python library or from the command line. It is published on PyPI as
`folder-crawler`; the command and the import name are `crawler`.

```bash
pip install folder-crawler
crawler stats --root ~/Downloads
```

## Features

- Handles any file type: Python code, documents, images, audio, video, archives and more.
- Scans every file by default, hidden ones included. Filters and ignored directories are
  opt-in.
- Bulk changes never touch version control data or Python environments, so cleaning a
  project never breaks its `.venv`.
- Archives are read and extracted within limits on size, member count and compression
  ratio, so a zip bomb stops with an error instead of filling the disk.
- Long operations show a progress meter, and Ctrl+C stops them cleanly.
- Lazy `os.scandir` traversal; memory grows with the tree's breadth, not its file count.
- All paths are returned as `str` in posix style (`/`), on every platform. Arguments
  accept `str` or `pathlib.Path`.
- Python 3.10+. `black` and `isort` are required dependencies (used by the Python
  source tools). Everything else is standard library.

## Contents

- [Features](#features)
- [Installation](#installation)
- [Quick start](#quick-start)
- [Command line](#command-line)
- [Library guide](#library-guide)
- [API reference](#api-reference)
- [Safety](#safety)
- [Layout](#layout)
- [Development](#development)

## Installation

```bash
pip install folder-crawler
```

This installs the `crawler` command and the importable `crawler` package.
`python -m crawler` works as well.

Windows Explorer packs large zip files with Deflate64, which Python cannot unpack on
its own. Install the `deflate64` extra to read and extract such members:

```bash
pip install "folder-crawler[deflate64]"
```

For development, see [Development](#development).

## Quick start

```python
from crawler import Crawler, FileFilter

crawler = Crawler("~/Downloads")
crawler.scan()  # every file below the root, sorted
images = crawler.find(FileFilter(category="images"))
duplicates = crawler.find_duplicates()
crawler.clear_cache(dry_run=True)
```

```bash
crawler stats --root ~/Downloads
crawler find --category images --root ~/Downloads
crawler find --ext log --root D:/ --remove
crawler compress backup.tar.gz src tests
```

## Command line

```text
crawler COMMAND [options] [arguments]
```

Options can go anywhere: `crawler find --ext log --root D:/` and
`crawler --root D:/ find --ext log` do the same thing. `crawler -h` lists the commands,
and `crawler COMMAND -h` shows the options and arguments of one command with examples.

### Global options

Every command accepts these.

| Option              | Meaning                                                               |
|---------------------|-----------------------------------------------------------------------|
| `--root DIR`        | Directory to work on (default: the current directory)                 |
| `--no-recursive`    | Look only at the top level of the root                                |
| `--ignore-dir NAME` | Skip directories with this name; repeat for more (default: none)      |
| `--default-ignores` | Skip the usual tool directories (`DEFAULT_IGNORE_DIRS`)               |
| `--follow-symlinks` | Enter symlinked directories (default: skip them)                      |
| `--sort-by`         | `name`, `type`, `date` or `size` (default: `name`)                    |
| `--sort-order`      | `asc` or `desc` (default: `asc`)                                      |
| `--no-progress`     | Never show progress meters (default: shown when stderr is a terminal) |
| `-v`, `--verbose`   | Also log debug messages                                               |
| `--version`         | Print the version                                                     |

### Commands

| Command                                         | What it does                                      |
|-------------------------------------------------|---------------------------------------------------|
| `tree`                                          | Print the directory tree                          |
| `find`                                          | List files, optionally filtered, and act on them  |
| `stats`                                         | File count and sizes by category and extension    |
| `clean-cache`                                   | Remove caches, never inside environments          |
| `dedupe`                                        | List duplicates and optionally remove them        |
| `remove-empty-dirs`                             | Remove empty directories                          |
| `move [FILE...] --to DIR`                       | Move files into a directory                       |
| `copy [FILE...] --to DIR`                       | Copy files into a directory                       |
| `remove [PATH...]`                              | Permanently delete files or directories           |
| `rename PATTERN REPLACEMENT [FILE...]`          | Replace text in file names                        |
| `rename-case [FILE...] --to {snake,camel,pascal}` | Change the naming style of file names           |
| `strip [FILE...]`                               | Strip comments and docstrings from Python files   |
| `join BUNDLE`                                   | Bundle text files into one file                   |
| `split BUNDLE --out DIR`                        | Rebuild files from a bundle                       |
| `compress ARCHIVE [SOURCE...]`                  | Create a `.zip`, `.tar.gz`/`.tgz` or `.gz` file   |
| `extract ARCHIVE [--to DIR] [--no-limits]`      | Extract a `.zip`, `.tar.gz`/`.tgz` or `.gz` file  |

Every command that changes files accepts `--dry-run`, which only logs what would
change.

### Chaining commands

Commands can be chained in two ways. Both pass paths from one step to the next.

**Shell pipes.** `find` prints one path per line. `move`, `remove`, `rename`,
`rename-case`, `compress` and `strip` read their paths from standard input when you give
none on the line, and they print the paths they produced: the new paths, the removed
paths, or the archive.

```bash
crawler find --ext log --root D:/ | crawler remove
crawler find --regex "invoice_.*\.docx$" | crawler compress invoices.zip | crawler move --to F:/archive
crawler find --name IMG_ | crawler rename IMG_ photo_ | crawler rename-case --to snake
```

Each step of a pipe needs its own `crawler`, because the shell starts every program
after `|` on its own.

**Chain options.** `find`, `move`, `copy`, `rename`, `rename-case`, `compress` and
`extract` accept steps that run after the command, in the order you give them:

| Option                          | Step                                                          |
|---------------------------------|---------------------------------------------------------------|
| `--move-to DIR`                 | Move the paths into `DIR`                                     |
| `--copy-to DIR`                 | Copy the paths into `DIR`; the next step gets the copies      |
| `--rename PATTERN REPLACEMENT`  | Replace text in the file names (`--regex` on `rename` applies) |
| `--rename-case CASE`            | Rename to `snake`, `camel` or `pascal`                        |
| `--compress ARCHIVE`            | Put the paths into `ARCHIVE`; the next step gets the archive  |
| `--remove`                      | Permanently delete the paths; must be the last step           |

```bash
crawler find --ext log --root D:/ --remove
crawler find --regex "invoice_.*\.docx$" --compress invoices.zip --move-to F:/archive
crawler find --name IMG_ --rename IMG_ photo_ --rename-case snake --dry-run
crawler find --ext pst ost --root E:/ --move-to E:/Mail --unique-names --dry-run
crawler find --ext pst ost --root E:/ --copy-to E:/Mail --unique-names
crawler extract photos.zip --to tmp --rename-case snake
```

How the steps share options:

- `--dry-run`, `--overwrite` and `--unique-names` apply to every step.
- With `--unique-names`, a file whose name is already taken in the target directory is
  moved or copied under the first free numbered name (`mail.pst`, `mail-01.pst`,
  `mail-02.pst`, ...), so nothing is skipped or replaced. It cannot be combined with
  `--overwrite`.
- Paths that arrive at `compress` from a pipe or an earlier step are stored relative to
  `--root` when you give one, or else to the deepest folder that holds them all, so
  folder structure is kept and names do not collide.

### Examples by command

```bash
# tree: --max-depth N, --hide-hidden, --show-size, --to-file FILE, --quiet
crawler tree
crawler tree --root ~/Projects --max-depth 2 --show-size
crawler tree --hide-hidden --quiet --to-file tree.md

# find filters: --name, --ext, --category, --glob, --regex, --ignore-case (-i),
#   --modified-after, --modified-before, --min-size, --max-size
# find output: --write-to FILE, --quiet; chain steps as above, --overwrite,
#   --unique-names, --dry-run
crawler find --root ~/Downloads                         # every file
crawler find --ext py md --name test
crawler find --category images --modified-after 2024-01-01
crawler find --min-size 10000000 --sort-by size --sort-order desc
crawler find --glob "report_*.pdf" --write-to reports.txt
crawler find --root D:/Backups --glob "old/Temp/*"     # files right in any old/Temp
crawler find --root D:/Backups --glob "old/Temp/**"    # every file below old/Temp
crawler find --glob "**/temp/*.log" --ignore-case       # any letter case
crawler find --regex "/old/Temp/" -i                    # paths are written with /

# stats: --json
crawler stats --root ~/Downloads
crawler stats --ignore-dir .venv --json

# clean-cache and remove-empty-dirs: --dry-run
crawler clean-cache --dry-run
crawler remove-empty-dirs --root ~/Projects

# dedupe: --by {content,name}, --remove, --keep {first,last}, --dry-run
crawler dedupe --root ~/Pictures
crawler dedupe --by name
crawler dedupe --remove --keep last --sort-by date --dry-run

# move and copy: --to DIR, --overwrite or --unique-names, --dry-run; remove: --dry-run
crawler move a.txt b.txt --to ~/Sorted --overwrite
crawler move a/mail.pst b/mail.pst --to E:/Mail --unique-names  # mail.pst, mail-01.pst
crawler copy report.docx --to ~/Backup                 # skipped if the name is taken
crawler copy a/mail.pst b/mail.pst --to E:/Mail --unique-names
crawler find --category images | crawler copy --to F:/photos --dry-run
crawler remove old.zip build --dry-run

# rename: --regex, --overwrite, --dry-run; rename-case: --to CASE, --dry-run
crawler rename IMG_ photo_ IMG_001.jpg IMG_002.jpg
crawler rename "\s+" _ "my file.txt" --regex
crawler rename-case myReport.pdf --to snake            # my_report.pdf

# strip: --no-comments, --no-docstrings, --no-isort, --no-black, --no-backup, --dry-run
crawler strip --dry-run                                # every .py file below the root
crawler strip app/main.py --no-docstrings --no-backup

# join: --ext EXT..., --extra-file NAME, --exclude-dir NAME; split: --out DIR, --overwrite
crawler join bundle.txt
crawler join bundle.txt --ext .py .toml --exclude-dir tests
crawler split bundle.txt --out restored

# compress: ARCHIVE first, then the sources (default: piped paths, or the root);
#   --overwrite, --dry-run
crawler compress src.tar.gz src tests
crawler compress backup.zip report.pdf photos
crawler compress server.log.gz server.log
crawler compress app.zip --root ~/Projects/app         # names relative to the root

# extract: --to DIR (default: next to the archive), --overwrite, --no-limits
crawler extract src.tar.gz --to restored
crawler extract server.log.gz
crawler extract disk-image.tar.gz --to E:/restore --no-limits  # beyond 16 GiB
```

**Behavior notes.**

- Relative file arguments start at the current directory, not at `--root`.
- Paths and results go to standard output, as UTF-8 when it is a pipe; log messages and
  progress meters go to standard error.
- Errors exit with status 1, and Ctrl+C exits with status 130.
- In Windows PowerShell 5.1, pipes between programs may garble non-ASCII file names;
  PowerShell 7, cmd and Unix shells pass them unchanged.

## Library guide

### Crawler and scan options

```python
from crawler import DEFAULT_IGNORE_DIRS, Crawler, ScanOptions

crawler = Crawler(
    "~/Projects",  # root; None means the current directory
    scan_options=ScanOptions(
        recursive=True,  # False: top level only
        ignore_dirs=DEFAULT_IGNORE_DIRS,  # directory names never entered (default: none)
        follow_symlinks=False,  # True: enter symlinked directories
        skip_protected=False,  # True: skip .git, site-packages and environments
    ),
    sort_by="size",  # "name" | "type" | "date" | "size"
    sort_order="desc",  # "asc" | "desc"
    show_progress=True,  # progress meters on standard error
)

crawler.root  # pathlib.Path, resolved
crawler.root_path  # the same as a posix-style str
crawler.scan()  # fills and returns crawler.file_paths
crawler.file_paths  # list[str], sorted with the crawler's settings

for path in crawler.iter_paths():  # lazy; nothing is stored
    ...
for path in crawler.iter_paths("~/Projects/app", include_dirs=True):
    ...

crawler.sort_paths(crawler.file_paths, "date", "asc")  # override the sort settings
crawler.group_by_category()  # {"images": [...], "documents": [...], ...}
```

`find`, `find_duplicates`, `stats`, `group_by_category`, `compress` and `join_package`
read `file_paths`. They call `scan()` for you the first time, so the explicit call is
only needed to refresh after outside changes.

### Search

`find()` without arguments returns every file. A `FileFilter` narrows the result; every
criterion you set must match. `stat` is only called when a size or date criterion is used.

```python
from datetime import datetime

from crawler import FileFilter

crawler.find()  # every file
crawler.find(FileFilter(name="report"))  # part of the file name, case-insensitive
crawler.find(FileFilter(extensions=["py", ".md"]))  # the dot is optional
crawler.find(FileFilter(category="images"))  # one of CATEGORIES
crawler.find(FileFilter(glob="report_*.pdf"))  # pattern for the file name
crawler.find(FileFilter(glob="old/Temp/**"))  # with a /: the end of the path
crawler.find(FileFilter(regex=r"/2023/.*\.jpe?g$"))  # searched in the full path
crawler.find(FileFilter(regex="/old/temp/", ignore_case=True))  # any letter case
crawler.find(FileFilter(modified_after="2024-01-01", modified_before=datetime.now()))
crawler.find(FileFilter(min_size=10_000_000, max_size=50_000_000))  # bytes

crawler.find(FileFilter(category="video"), write_to="videos.txt")  # one path per line

FileFilter(extensions=["py"]).matches("/src/app.py")  # True
FileFilter(min_size=1).needs_stat  # True: matching reads file sizes
```

Dates accept `YYYY-MM-DD`, `YYYY-MM-DDTHH:MM:SS`, `YYYY-MM-DD HH:MM:SS` or a `datetime`.

### Categories

```python
from crawler import CATEGORIES, FILE_CATEGORIES, categorize

categorize("holiday.HEIC")  # 'images'
categorize("backup.tar.gz")  # 'archives' (the last extension counts)
categorize("notes.xyz")  # 'other'
CATEGORIES  # ('python', 'code', 'data', ..., 'other')
FILE_CATEGORIES["audio"]  # frozenset({'.mp3', '.flac', ...})
```

Categories: `python`, `code`, `data`, `documents`, `spreadsheets`, `presentations`,
`images`, `audio`, `video`, `archives`, `executables`, `other`.

### Duplicates

```python
groups = crawler.find_duplicates()  # by content: size, then first 64 KiB, then full hash
for group in groups:
    print(group.key, group.size, group.files)

crawler.find_duplicates("name")  # same file name, any content; size is None
crawler.find_duplicates(remove=True, keep="first", dry_run=True)  # preview
crawler.find_duplicates(remove=True, keep="last")  # delete all but one per group
```

Empty files are ignored when comparing by content. `keep` picks the first or last file of
each group in the crawler's sort order. Files inside version control data or Python
environments are listed but never deleted, and never cause another copy to be deleted.

### Move, copy, rename and delete

All of these keep `file_paths` in step with the disk, even when they are interrupted,
and accept `dry_run=True`.

```python
crawler.move(crawler.find(FileFilter(category="images")), "~/Sorted/images")
crawler.move(["a.txt"], "~/Sorted", overwrite=True)  # replace existing targets
crawler.move(  # never skip or replace: a taken name becomes mail-01.pst, mail-02.pst
    crawler.find(FileFilter(extensions=[".pst", ".ost"])), "E:/Mail", unique_names=True
)
crawler.copy(["report.docx"], "~/Backup")  # skipped when ~/Backup/report.docx exists
crawler.copy(["report.docx"], "~/Backup", overwrite=True)  # replace it
crawler.copy(["a/mail.pst", "b/mail.pst"], "E:/Mail", unique_names=True)

crawler.batch_rename(crawler.find(FileFilter(name="IMG_")), "IMG_", "photo_")
crawler.batch_rename(paths, r"\s+", "_", regex=True)  # regular expression
crawler.rename_case(paths, "snake")  # myReport.pdf -> my_report.pdf
crawler.rename_case(paths, "camel")  # user_notes.txt -> userNotes.txt
crawler.rename_case(paths, "pascal")  # user_notes.txt -> UserNotes.txt

crawler.remove(["~/Downloads/old.zip", "build"])  # permanent delete, no trash
crawler.remove_empty_dirs()  # deepest first
```

What they return:

- `move` returns the new paths and `copy` the paths of the copies.
- `batch_rename` and `rename_case` return `(old_path, new_path)` pairs.
- `remove` and `remove_empty_dirs` return the removed paths.

When a target exists:

- For `move` and `copy`, a file is skipped when its target already exists, unless
  `overwrite=True` replaces the target or `unique_names=True` moves or copies the file
  under the first free numbered name (see `UniqueNames` below).
- Names are compared without regard to case, and `move` leaves files already in
  `destination` as they are.
- Passing both `overwrite` and `unique_names` raises `ValueError`.

How `copy` works:

- It keeps modification times.
- It writes each file under a temporary name and renames it once complete.
- It copies directories with their contents, and adds the copies below the root to
  `file_paths`.

A case-only rename works on case-insensitive file systems too.

### Cleaning caches

```python
crawler.clear_cache(dry_run=True)  # preview
crawler.clear_cache()
crawler.clear_cache(dir_patterns=["__pycache__", "htmlcov"], file_patterns=["*.log"])
```

By default this removes `DEFAULT_CACHE_DIR_PATTERNS` (`__pycache__`, `.pytest_cache`,
`.mypy_cache`, `.ruff_cache`, `.pytype`, `.ipynb_checkpoints`) and
`DEFAULT_CACHE_FILE_PATTERNS` (`*.pyc`, `*.pyo`, `.DS_Store`, `Thumbs.db`). Patterns use
`fnmatch` syntax and match names. See [Safety](#safety) for what is never touched.

### Compression

```python
from crawler import (
    archive_format,
    compress,
    compress_gz,
    compress_tar_gz,
    compress_zip,
    decompress_gz,
    extract,
    extract_tar_gz,
    extract_zip,
)

compress(["report.pdf", "photos"], "backup.zip")  # format follows the extension
compress(["src", "tests"], "src.tar.gz", overwrite=True, show_progress=True)
compress(["/data/app/src/main.py"], "app.zip", root="/data/app")  # stored as src/main.py
extract("backup.zip", "restored")
extract("src.tar.gz")  # next to the archive
extract("backup.zip", "restored", overwrite=True)

compress_zip(["photos"], "photos.zip")
compress_tar_gz(["~/Pictures/2024"], "photos.tgz", root="~/Pictures")
extract_zip("photos.zip", "out", show_progress=True)
extract_tar_gz("photos.tgz", "out")

compress_gz("server.log")  # server.log.gz, the source is kept
compress_gz("server.log", "archive/server.log.gz", overwrite=True)
decompress_gz("server.log.gz")  # server.log
decompress_gz("server.log.gz", "copy.log")

archive_format("backup.tgz")  # 'tar.gz'

crawler.compress("docs.zip", crawler.find(FileFilter(category="documents")))
crawler.compress("everything.tar.gz")  # every scanned file
```

- Without `root`, each source is stored under its own name and directories keep their
  structure, empty subdirectories included.
- `Crawler.compress` stores names relative to the crawler's root.
- All functions return the paths they wrote.
- An existing archive raises `FileExistsError` unless `overwrite=True`; existing
  extracted files are kept and skipped unless `overwrite=True`.

### Archive limits and streaming

Extraction stops with `ExtractionLimitError` when an archive grows past its limits. Read
archive members one at a time, without extracting them, with `iter_archive_members`:

```python
import hashlib

from crawler import (
    DEFAULT_EXTRACTION_LIMITS,
    NO_EXTRACTION_LIMITS,
    ExtractionLimits,
    extract,
    is_archive_name,
    iter_archive_members,
)

limits = ExtractionLimits(
    max_total_bytes=50 * 1024**3,  # uncompressed bytes per archive (default: 16 GiB)
    max_members=100_000,  # files per archive (default: 100000)
    max_ratio=200.0,  # uncompressed to compressed bytes (default: 200.0)
    ratio_floor_bytes=16 * 1024**2,  # ratio checked past this many bytes (default)
)
extract("backup.zip", "restored", limits=limits)
extract("disk-image.tar.gz", "E:/restore", limits=NO_EXTRACTION_LIMITS)
extract("backup.zip", "restored")  # DEFAULT_EXTRACTION_LIMITS

is_archive_name("2019.tar.gz")  # True
is_archive_name("photos.7z")  # False

for member, reader in iter_archive_members("backup.zip", limits=limits):
    if reader is None:
        print(member.name, member.reason)  # encrypted, unsupported compression, link
        continue
    digest = hashlib.blake2b(reader.read()).hexdigest()
    member.name, member.size, member.mtime, member.compressed_size

with open("download.bin", "rb") as handle:
    for member, reader in iter_archive_members(handle, name="download.zip"):
        ...
```

Limits are checked against the bytes actually read, never against the sizes an archive
header claims. `None` turns one limit off.

`iter_archive_members` yields `(ArchiveMember, reader)` pairs for zip, tar.gz and gz
archives and leaves out directories. It yields `None` instead of a reader for members
it cannot read; `ArchiveMember.readable` is then false and `ArchiveMember.reason` says
why. Those members are:

- encrypted zip members;
- zip members packed with a method that cannot be unpacked: PPMd or Implode (unpack
  those with 7-Zip), and Deflate64 without the `deflate64` extra (see
  [Installation](#installation));
- links and special files in tar archives.

Also:

- A reader is valid only until the next member is requested.
- A `.gz` file is one member named after it without `.gz`, and its `size` is `None`.
- A zip archive passed as a file object must be seekable; `name` tells the format of an
  archive passed as a file object.

### File names

```python
from crawler import WINDOWS_RESERVED_NAMES, UniqueNames, safe_filename, slugify
from crawler import split_extension

safe_filename("Q1: budget?.xlsx")  # 'Q1_ budget_.xlsx'
safe_filename("CON.txt")  # 'CON_.txt'
safe_filename("notes. ")  # 'notes'
safe_filename("a" * 300 + ".pdf", max_length=100)  # 96 a's, then '.pdf'
safe_filename("a|b.txt", replacement="-")  # 'a-b.txt'

slugify("Invoice Acme March 2024")  # 'invoice-acme-march-2024'
slugify("İstanbul Şirket Raporu")  # 'istanbul-sirket-raporu'
slugify("Q1 Report", separator="_")  # 'q1_report'

split_extension("backup.tar.gz")  # ('backup', '.tar.gz')
split_extension(".env")  # ('.env', '')
"nul" in WINDOWS_RESERVED_NAMES  # True

names = UniqueNames("E:/Mail")  # E:/Mail already holds mail.pst
names.reserve("box.ost")  # 'box.ost'
names.reserve("Mail.pst")  # 'Mail-01.pst'
names.reserve("mail.pst")  # 'mail-02.pst'
names.reserve("backup.tar.gz")  # 'backup.tar.gz'; a clash gives 'backup-01.tar.gz'
```

- **`safe_filename`** changes a name as little as needed to be valid on Windows, macOS
  and Linux:
  - forbidden characters become `replacement` (default: `_`);
  - whitespace runs become one space, and trailing dots and spaces go;
  - device names such as `CON` get a trailing `_`;
  - the stem is shortened to fit `max_length` (default: 200), with the extension kept.
- **`slugify`** lowercases, turns accented Latin letters into ASCII (Turkish, German
  and Nordic letters included), keeps letters of other scripts, and joins the words
  with `separator` (default: `-`).
- **`split_extension`** keeps `.tar.gz`, `.tar.bz2` and `.tar.xz` together. It does not
  treat a leading dot, a suffix over ten characters or a suffix with a space as an
  extension.
- **`UniqueNames(directory)`** hands out names that are free in `directory`, which may
  not exist yet. `reserve(name)` returns `name`, or the first free `stem-NN.ext` form of
  it, and marks it taken. Names on disk and names reserved earlier both count, without
  regard to case, so a dry run plans the same names as a real run.

### Case conversion

```python
from crawler import camel_to_snake, convert_case, snake_to_camel

camel_to_snake("HTTPResponseCode")  # 'http_response_code'
camel_to_snake("getHTTP2Url")  # 'get_http2_url'
snake_to_camel("user_id")  # 'userId'
snake_to_camel("user_id", upper_first=True)  # 'UserId'
convert_case("my file-name", "camel")  # 'myFileName'
convert_case("userId", "pascal")  # 'UserId'
convert_case("_private_name", "camel")  # '_privateName'
```

Words are split at underscores, hyphens, whitespace and case changes; acronyms stay
together, and leading and trailing underscores are kept.

### Tree and statistics

```python
lines = crawler.build_tree_lines(max_depth=2, show_hidden=False, show_size=True)
print("\n".join(lines))
crawler.write_tree("tree.md", max_depth=3, show_hidden=True, show_size=False)

summary = crawler.stats()
summary.root, summary.file_count, summary.total_size, summary.total_size_human
summary.by_category["images"].count, summary.by_category["images"].size
summary.by_extension[".py"]  # Tally(count=..., size=...)
summary.to_dict()  # plain values for json.dumps
```

`write_tree` writes a Markdown file with the tree in a fenced block and returns the
lines. Breakdowns are ordered from the largest total size to the smallest.

### Python source tools

```python
from crawler import Crawler, StripOptions, strip_source

# Strip comments and docstrings in place, then sort imports (isort) and format (Black).
crawler.strip_comments_and_docstrings(dry_run=True)
crawler.strip_comments_and_docstrings(
    ["app/main.py"],
    options=StripOptions(
        strip_comments=True,
        strip_docstrings=False,
        run_isort=True,
        run_black=True,
    ),
    backup_suffix=None,  # default ".bak" keeps a copy next to each changed file
)
strip_source("x = 1  # comment\n")  # 'x = 1\n'

# Bundle text files into one file, for example to share a code base, and rebuild them.
bundle = crawler.join_package("bundle.txt")  # every text file
crawler.join_package(
    "bundle.txt",
    include_extensions=[".py", ".toml"],
    extra_files=["README.md", "Makefile"],  # exact names added to the extensions
    exclude_dirs=["tests"],
)
Crawler.split_package(bundle, "restored", overwrite=False)
```

- Without `files`, stripping only touches `.py` files outside version control data and
  environments. Files that are not valid Python are skipped.
- Stripping docstrings goes through `ast.unparse`, which also drops all comments.
- `join_package` leaves out binary files, version control data and environments.
- `extra_files` only matters together with `include_extensions` (default:
  `DEFAULT_BUNDLE_EXTRA_FILES`).

### Progress and interruption

```python
import sys

from crawler import Crawler, ProgressMeter

crawler = Crawler("D:/", show_progress=True)

with ProgressMeter("Copying", total=len(files), unit="files") as meter:
    for path in meter.track(files):  # or call meter.advance() yourself
        ...

ProgressMeter("Scanning", enabled=False)  # counts, but never draws
ProgressMeter("Scanning", stream=sys.stdout)  # default: sys.stderr
```

A meter only appears when an operation runs longer than half a second. When you press
Ctrl+C, `KeyboardInterrupt` propagates as usual, but the meter line is finished with
"interrupted", output files are never left half-written, `file_paths` matches the disk,
and an interrupted `scan()` keeps the previous results.

### Building blocks

Each step is usable without a `Crawler`:

```python
from crawler import (
    ScanOptions,
    TreeRenderer,
    find_cache_items,
    find_duplicate_groups,
    human_size,
    iter_bundled_files,
    iter_paths,
    join_files,
    sort_paths,
    split_bundle,
)

options = ScanOptions(ignore_dirs={".git"})
paths = list(iter_paths("/data", options))
paths_and_dirs = list(iter_paths("/data", options, include_dirs=True))
newest_first = sort_paths(paths, "date", "desc")
groups = find_duplicate_groups(paths, "content", show_progress=True)

items = find_cache_items(
    "/data", ["__pycache__"], ["*.pyc"], options, show_progress=False
)
items.directories, items.files

lines = TreeRenderer(
    root="/data",
    options=options,
    max_depth=2,
    show_hidden=True,
    show_size=True,
    sort_by="name",
    sort_order="asc",
).render()

join_files("/data", paths, "bundle.txt", show_progress=True)  # returns the file count
for relative_path, content in iter_bundled_files("bundle.txt"):
    ...
split_bundle("bundle.txt", "restored", overwrite=True)

human_size(1536)  # '1.5 KB'
```

Helpers for tools built on the package:

```python
from pathlib import Path

from crawler import (
    HEAD_HASH_BYTES,
    ExtractionBudget,
    ExtractionLimits,
    LimitedReader,
    atomic_path,
    hash_file,
    normalize_path,
)

normalize_path("~/Downloads/../Docs")  # '/home/me/Docs', absolute and posix style
hash_file("/data/a.txt")  # BLAKE2b hex digest, read in 1 MiB chunks
hash_file("/data/big.iso", chunk_size=4 * 1024**2)
HEAD_HASH_BYTES  # 65536, the prefix size duplicate detection hashes first

with atomic_path(Path("report.csv")) as temporary:  # moved into place on success
    temporary.write_text("a,b\n", encoding="utf-8")

budget = ExtractionBudget(ExtractionLimits(), "backup.zip", compressed_size=1024)
with open("member.bin", "rb") as raw:
    reader = LimitedReader(raw, budget, member_name="member.bin", compressed_size=512)
    data = reader.read()  # raises ExtractionLimitError past a limit
    reader.bytes_read
```

## API reference

Everything below is importable from `crawler`. Optional arguments after `*` are
keyword-only.

### `Crawler`

| Member | Description |
|--------|-------------|
| `Crawler(root=None, *, scan_options=None, sort_by="name", sort_order="asc", show_progress=False)` | Raises `FileNotFoundError` or `NotADirectoryError` for a bad root and `ValueError` for bad sort options |
| `root`, `root_path`, `scan_options`, `sort_by`, `sort_order`, `show_progress`, `file_paths` | Settings and scanned paths |
| `scan()` | Scan the root; return and store the sorted paths |
| `iter_paths(start=None, *, include_dirs=False)` | Lazily yield paths below `start` |
| `sort_paths(paths, sort_by=None, sort_order=None)` | Sort with the crawler's settings unless overridden |
| `group_by_category()` | Scanned files by category |
| `find(filters=None, *, write_to=None)` | Matching files; all of them without filters |
| `find_duplicates(by="content", *, remove=False, keep="first", dry_run=False)` | `list[DuplicateGroup]` |
| `move(files, destination, *, overwrite=False, unique_names=False, dry_run=False)` | New paths; `unique_names` numbers clashing names instead of skipping |
| `copy(files, destination, *, overwrite=False, unique_names=False, dry_run=False)` | Paths of the copies; same options as `move` |
| `remove(files, *, dry_run=False)` | Removed paths |
| `clear_cache(*, dir_patterns=DEFAULT_CACHE_DIR_PATTERNS, file_patterns=DEFAULT_CACHE_FILE_PATTERNS, dry_run=False)` | Removed paths |
| `remove_empty_dirs(*, dry_run=False)` | Removed directories |
| `batch_rename(files, pattern, replacement, *, regex=False, dry_run=False)` | `(old, new)` pairs |
| `rename_case(files, case, *, dry_run=False)` | `(old, new)` pairs; `case` is `"snake"`, `"camel"` or `"pascal"` |
| `build_tree_lines(*, max_depth=None, show_hidden=True, show_size=False)` | Tree lines |
| `write_tree(output_file, *, max_depth=None, show_hidden=True, show_size=False)` | Tree lines, also written as Markdown |
| `stats()` | `Summary` |
| `strip_comments_and_docstrings(files=None, *, options=None, backup_suffix=".bak", dry_run=False)` | Changed files |
| `join_package(output_file, *, include_extensions=None, extra_files=DEFAULT_BUNDLE_EXTRA_FILES, exclude_dirs=())` | Bundle path |
| `Crawler.split_package(bundle_file, output_dir, *, overwrite=False)` | Restored paths (static method) |
| `compress(archive, files=None, *, overwrite=False)` | Archive path |

### Options and results

| Name | Fields or methods |
|------|-------------------|
| `ScanOptions` | `recursive=True`, `ignore_dirs=frozenset()`, `follow_symlinks=False`, `skip_protected=False` (frozen) |
| `FileFilter` | `name`, `extensions`, `category`, `glob`, `regex`, `ignore_case`, `modified_after`, `modified_before`, `min_size`, `max_size`; `matches(path)`, `needs_stat` |
| `StripOptions` | `strip_comments=True`, `strip_docstrings=True`, `run_isort=True`, `run_black=True` (frozen) |
| `DuplicateGroup` | `key`, `size`, `files` |
| `Summary` | `root`, `file_count`, `total_size`, `by_extension`, `by_category`, `total_size_human`, `to_dict()` |
| `Tally` | `count`, `size` |
| `CacheItems` | `directories`, `files` |
| `TreeRenderer` | `root`, `options`, `max_depth`, `show_hidden`, `show_size`, `sort_by`, `sort_order`; `render()` |
| `ProgressMeter` | `ProgressMeter(description, *, total=None, unit="files", enabled=True, stream=None)`; `advance(count=1)`, `track(items)`, `close(*, is_interrupted=False)`, `completed` |
| `ProtectedPaths` | `contains_file(path)`, `contains_dir(directory)` |
| `UniqueNames` | `UniqueNames(directory)`; `reserve(name)` returns `name` or its first free `stem-NN.ext` form and marks it taken, ignoring case; `directory` |
| `ExtractionLimits` | `max_total_bytes=16 GiB`, `max_members=100000`, `max_ratio=200.0`, `ratio_floor_bytes=16 MiB`; `None` turns a limit off (frozen) |
| `ArchiveMember` | `name`, `size` (`None` for `.gz`), `mtime`, `compressed_size`, `readable=True`, `reason=None` (why a member cannot be read) (frozen) |
| `ExtractionBudget` | `ExtractionBudget(limits, archive_name, *, compressed_size=None)`; `add_member()`, `add_bytes(count)`, `members`, `total_bytes`; counts one archive against its limits |
| `LimitedReader` | `LimitedReader(reader, budget, *, member_name, compressed_size=None)`; `read(size=-1)`, `close()`, `bytes_read`; a binary stream that charges every read to `budget` |
| `SortBy`, `SortOrder`, `DuplicateBy`, `KeepWhich`, `NameCase`, `ArchiveFormat` | `Literal` types of the accepted strings |

### Functions

| Function | Returns |
|----------|---------|
| `iter_paths(start, options=None, *, include_dirs=False)` | Iterator of paths |
| `sort_paths(paths, sort_by="name", sort_order="asc")` | Sorted list |
| `categorize(path)` | Category name |
| `find_duplicate_groups(paths, by="content", *, show_progress=False)` | `list[DuplicateGroup]` |
| `find_cache_items(root, dir_patterns, file_patterns, options=None, *, show_progress=False)` | `CacheItems`, nothing deleted |
| `is_environment_dir(directory)` | Whether it holds `pyvenv.cfg` or `conda-meta` |
| `compress(sources, archive, *, root=None, overwrite=False, show_progress=False)` | Archive path |
| `compress_zip(...)`, `compress_tar_gz(...)` | Same arguments as `compress` |
| `extract(archive, destination=None, *, overwrite=False, show_progress=False, limits=None)` | Extracted paths; `limits=None` means `DEFAULT_EXTRACTION_LIMITS` |
| `extract_zip(archive, destination, *, ...)`, `extract_tar_gz(archive, destination, *, ...)` | Same keywords as `extract` |
| `iter_archive_members(archive, *, name=None, limits=None)` | Iterator of `(ArchiveMember, reader or None)` |
| `is_archive_name(name)` | Whether the name ends with `.zip`, `.tar.gz`, `.tgz` or `.gz` |
| `compress_gz(source, target=None, *, overwrite=False)` | Compressed path |
| `decompress_gz(source, target=None, *, overwrite=False)` | Decompressed path |
| `archive_format(path)` | `"zip"`, `"tar.gz"` or `"gz"` |
| `camel_to_snake(text)`, `snake_to_camel(text, *, upper_first=False)`, `convert_case(text, case)` | Converted name |
| `safe_filename(name, *, max_length=200, replacement="_")` | A name valid on every platform |
| `slugify(text, *, separator="-")` | Lowercase words joined by `separator` |
| `split_extension(name)` | `(stem, extension)` |
| `strip_source(source, options=None)` | Stripped and formatted source |
| `join_files(root, paths, output_file, *, show_progress=False)` | Number of bundled files |
| `iter_bundled_files(bundle_file)` | Iterator of `(relative_path, content)` |
| `split_bundle(bundle_file, output_dir, *, overwrite=False)` | Restored paths |
| `human_size(num_bytes)` | Such as `"3.2 MB"` |
| `normalize_path(path)` | Absolute posix-style `str`, `~` expanded, symlinks kept |
| `hash_file(path, chunk_size=1048576)` | BLAKE2b hex digest of the whole file |
| `atomic_path(target)` | Context manager yielding a temporary `Path` next to `target`, moved into place on success and deleted on failure |

### Constants

| Constant | Contents |
|----------|----------|
| `DEFAULT_IGNORE_DIRS` | Opt-in preset: `.git`, `.hg`, `.svn`, `node_modules`, `venv`, `.venv`, `env`, `.tox`, `.nox`, `.idea`, `.vscode`, `__pycache__`, `.mypy_cache`, `.pytest_cache`, `.ruff_cache`, `dist`, `build` |
| `DEFAULT_CACHE_DIR_PATTERNS`, `DEFAULT_CACHE_FILE_PATTERNS` | Defaults of `clear_cache` |
| `PROTECTED_DIR_NAMES`, `ENVIRONMENT_MARKERS` | What bulk changes never enter |
| `DEFAULT_BUNDLE_EXTRA_FILES` | `pyproject.toml`, `setup.py`, `setup.cfg`, `requirements.txt`, `README.md` |
| `CATEGORIES`, `FILE_CATEGORIES` | Category names and their extensions |
| `DEFAULT_EXTRACTION_LIMITS`, `NO_EXTRACTION_LIMITS` | `ExtractionLimits()`, and limits that are all off |
| `HEAD_HASH_BYTES` | `65536`, the prefix hashed before whole files when finding duplicates |
| `WINDOWS_RESERVED_NAMES` | Lowercase device names: `con`, `prn`, `aux`, `nul`, `com1`-`com9`, `lpt1`-`lpt9` |
| `__version__` | Package version |

### Exceptions

| Exception | Raised when |
|-----------|-------------|
| `CrawlerError` | Base class of the errors below |
| `BundleFormatError` | A bundle has missing or mismatched markers (also a `ValueError`) |
| `UnsafePathError` | An archive or bundle member would land outside its destination (also a `ValueError`) |
| `ExtractionLimitError` | An archive produced more bytes or members, or a higher compression ratio, than its limits allow (also a `ValueError`) |
| `UnsupportedArchiveError` | An archive name has no known extension (also a `ValueError`) |

File system problems raise the usual `OSError` subclasses, such as `FileExistsError`.

```python
from crawler import CrawlerError, UnsafePathError, extract

try:
    extract("download.zip", "out")
except UnsafePathError as exc:
    print(f"Refused: {exc}")
except CrawlerError as exc:
    print(f"Failed: {exc}")
```

## Safety

- **Protected directories.** Cache cleaning, empty directory removal, duplicate removal,
  default source stripping and bundling never enter `.git`, `.hg`, `.svn`,
  `site-packages`, `dist-packages`, or a directory holding `pyvenv.cfg` or `conda-meta`
  (venv, virtualenv, uv and conda environments). A root inside such a directory is left
  alone completely. Read-only operations such as `scan`, `find` and `stats` still see
  every file.
- **Cache defaults.** Patterns that can hold an environment or installed package
  metadata, such as `.tox`, `.nox`, `*.egg-info` or `.cache`, are not in the defaults.
- **Interrupt-safe writes.** Archives, bundles, extracted files, stripped sources, tree
  files and search results are written to a temporary file first and moved into place
  once complete.
- **Extraction.** Archive and bundle members that would land outside the destination
  raise `UnsafePathError`; links and special files in tar archives, and encrypted zip
  members and zip members with an unsupported compression method (such as PPMd, or
  Deflate64 without the `deflate64` extra), are skipped with a warning. Archives that pass their `ExtractionLimits` raise
  `ExtractionLimitError`, checked on the bytes actually read.
- **No silent overwrites.** `move`, `copy` and the renames skip a file whose target
  exists; `overwrite=True` (`--overwrite`) replaces it, and `unique_names=True`
  (`--unique-names`) moves or copies it under a free numbered name instead.
- **Dry runs.** Every method and command that changes files accepts a dry run.

## Layout

The implementation modules are private; the public API is re-exported from
`crawler/__init__.py`.

| Module                                      | Responsibility                                       |
|---------------------------------------------|------------------------------------------------------|
| `_core.py`                                  | `Crawler`: settings and `file_paths`                 |
| `_scanning.py`                              | `ScanOptions`, `os.scandir` traversal, path helpers  |
| `_protection.py`, `_defaults.py`            | Protected directories and default patterns           |
| `_sorting.py`, `_filtering.py`              | Path sorting and `FileFilter`                        |
| `_categories.py`                            | Extension to category mapping                        |
| `_duplicates.py`                            | Duplicate detection                                  |
| `_cleaning.py`                              | Cache discovery and deletion                         |
| `_compression.py`                           | zip, tar.gz and gz creation and extraction           |
| `_archives.py`, `_deflate64.py`             | Archive streaming, extraction limits, Deflate64      |
| `_filenames.py`                             | Safe file names, slugs and numbered unique names     |
| `_naming.py`                                | snake_case, camelCase and PascalCase conversion      |
| `_progress.py`, `_atomic.py`                | Progress meters and interrupt-safe file writes       |
| `_tree.py`, `_summary.py`, `_formatting.py` | Tree rendering, statistics, size formatting          |
| `_python_source.py`, `_bundle.py`           | Source stripping, bundling and splitting             |
| `_exceptions.py`                            | `CrawlerError` and its subclasses                    |
| `_cli.py`, `__main__.py`                    | Command line                                         |

`examples/move_mailboxes.py` is a small script built on the API: it moves, or with
`--copy` copies, every `.pst` and `.ost` file below a folder into one folder with
`unique_names=True` (`python examples/move_mailboxes.py SOURCE DESTINATION [--copy]
[--dry-run]`).

## Development

Clone the repository and install it in editable mode with the test and lint tools:

```bash
git clone https://github.com/dotzetazeta/folder-crawler.git
cd folder-crawler
pip install -e ".[dev,deflate64]"
black src tests
isort src tests
ruff check src tests
mypy src
pytest
```

Publishing a GitHub release (tag `vX.Y.Z`) builds the package and uploads it to PyPI
through [`publish.yml`](https://github.com/dotzetazeta/folder-crawler/blob/master/.github/workflows/publish.yml), with PyPI trusted publishing.

## License

MIT; see [LICENSE](https://github.com/dotzetazeta/folder-crawler/blob/master/LICENSE).
