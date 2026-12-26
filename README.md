# Crawler

[![Version](https://img.shields.io/pypi/v/folder-crawler.svg?maxAge=86400)](https://pypi.org/project/folder-crawler/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](https://github.com/dotzetazeta/folder-crawler/blob/main/LICENSE)
[![Downloads](https://static.pepy.tech/badge/folder-crawler/month)](https://pepy.tech/project/folder-crawler)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/dotzetazeta/folder-crawler/badge)](https://scorecard.dev/viewer/?uri=github.com/dotzetazeta/folder-crawler)
[![Codecov](https://codecov.io/gh/dotzetazeta/folder-crawler/branch/main/graph/badge.svg)](https://codecov.io/gh/dotzetazeta/folder-crawler)
[![CI](https://github.com/dotzetazeta/folder-crawler/actions/workflows/ci.yml/badge.svg)](https://github.com/dotzetazeta/folder-crawler/actions/workflows/ci.yml)

| **Overview** | [Library](docs/library.md) | [Command line](docs/command-line.md) | [Installation](docs/installation.md) | [API reference](docs/api-reference.md) |
|---|---|---|---|---|

Find, sort, clean, compare and pack the files of a folder, from Python or the command line.

- **Find** files by name, type, size, date, text, properties, or inside archives
- **Move, copy and rename** them, sorted into subfolders by date or type
- **Clean up** duplicates, caches and empty folders
- **Pack** what you found into a `.zip` or `.tar.gz`, and unpack those and `.7z` files safely
- **Lose nothing:** an existing file is not replaced unless you ask, and moves can be undone

## Install

```bash
pip install folder-crawler
```

The package is called `folder-crawler` on PyPI. In Python and in the terminal it is `crawler`.
Two features need something more, see [Installation](docs/installation.md): searching file
properties needs ExifTool, and formatting Python code needs the extra `python`.

## Quick start

Everything starts with a `Crawler` for a folder. `downloads` and `project` stand for your own.

### 1. Find files

```python
from crawler import Crawler

crawler = Crawler("downloads")
for path in crawler.find(category="images", min_size="1 MB"):
    print(path)
```

```bash
crawler find --root downloads --category images --min-size 1MB
```

Without criteria, `find()` returns every file, hidden ones too.

### 2. Move, copy or rename them

```python
from crawler import Crawler

crawler = Crawler("downloads")
photos = crawler.find(category="images")
crawler.move(photos, "photos", subfolder="{modified:%Y/%m}", if_exists="rename")
crawler.undo()  # puts them back
```

```bash
crawler find --root downloads --category images --move-to photos --subfolder "{modified:%Y/%m}" --if-exists rename
crawler undo
```

### 3. Pack them into an archive

```python
from crawler import Crawler

crawler = Crawler("project")
logs = crawler.find("*.log", modified_before="2024-01-01")
crawler.compress(logs, "logs.zip", remove_originals=True)
```

```bash
crawler find "*.log" --root project --modified-before 2024-01-01 --compress logs.zip --remove-originals
```

The originals are deleted only after the archive was read back and compared with them.

### 4. Delete extra copies

```python
from crawler import Crawler

crawler = Crawler("downloads")
crawler.remove_duplicates(dry_run=True)  # only says which ones
crawler.remove_duplicates(to_trash=True)  # keeps the oldest of each group
```

```bash
crawler dedupe --root downloads --remove --to-trash
```

## Which method do I need?

| You want to | Use | In a terminal |
|---|---|---|
| list files | `find()` | `crawler find` |
| know size, date and type of files | `file_info()` | `crawler find --format csv` |
| search inside archives | `find_in_archives()` | `crawler find --inside-archives` |
| sort files into folders | `move()`, `copy()` | `crawler move`, `crawler copy` |
| give files new names | `rename()`, `rename_case()` | `crawler rename`, `crawler rename-case` |
| take a move or rename back | `undo()` | `crawler undo` |
| delete files | `remove()` | `crawler remove` |
| find or delete duplicates | `find_duplicates()`, `remove_duplicates()` | `crawler dedupe` |
| find what another folder has already | `find_copies_of()` | `crawler dedupe --copies-of` |
| compare a folder with its backup | `compare()` | `crawler compare` |
| pack and unpack | `compress()`, `extract()` | `crawler compress`, `crawler extract` |
| delete caches and empty folders | `clean_cache()`, `remove_empty_dirs()` | `crawler clean-cache`, `crawler remove-empty-dirs` |
| draw or measure a folder | `tree()`, `stats()` | `crawler tree`, `crawler stats` |
| strip comments, or join code into one file | `strip()`, `join()` | `crawler strip`, `crawler join` |

## When something goes wrong

- **A name is taken:** nothing is moved, and `FileExistsError` says so. Choose
  `if_exists="skip"`, `"overwrite"` or `"rename"`.
- **A file fails:** the others go on. Then `IncompleteError` tells in `.failed` which files
  failed and why, and in `.done` what worked.
- **Not sure?** Every method that changes files takes `dry_run=True`. It makes the same checks
  and changes nothing.

On the command line, failed files are listed, and the exit status is 1.

## Good to know

- `Crawler` reads the folder once. After another program changed it, call `scan()`.
- `undo()` takes back moves and renames. It does not bring back deleted or replaced files.
- `remove()` deletes for good. With `to_trash=True` it uses the recycle bin.
- Cleaning and duplicate removal never touch `.git` or Python environments.
- `contains=` reads text files, not the text in Word or PDF files.
- Paths come back as text with `/`, on Windows too.
- It needs Python 3.10 or newer and runs on Windows, macOS and Linux.

## Next

- **Use it in your code:** [Library](docs/library.md)
- **Use it in a terminal:** [Command line](docs/command-line.md)
- **Look up a name:** [API reference](docs/api-reference.md)
- **Come from version 1:** [Changelog](CHANGELOG.md)
- **Work on it:** [Contributing](CONTRIBUTING.md) · [Report a security problem](SECURITY.md)
