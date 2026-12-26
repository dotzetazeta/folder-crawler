# Library

| [Overview](../README.md) | **Library** | [Command line](command-line.md) | [Installation](installation.md) | [API reference](api-reference.md) |
|---|---|---|---|---|

- **Start:** [a crawler](#a-crawler) · [when something fails](#when-something-fails)
- **Find:** [files](#find-files) · [size and date](#size-date-and-type) · [properties](#properties) ·
  [inside archives](#inside-archives) · [duplicates](#duplicates) · [differences](#compare-two-folders)
- **Change:** [move and copy](#move-and-copy) · [rename](#rename) · [undo](#undo) · [delete](#delete) ·
  [clean](#clean)
- **Pack:** [compress](#compress) · [extract](#extract)
- **More:** [code](#python-code) · [statistics](#tree-and-statistics) · [recipes](#recipes) ·
  [progress](#progress-and-logging) · [helpers](#helpers-for-other-programs)

The examples use folders such as `downloads` and `project`. Replace them with your own.

## A crawler

```python
from crawler import Crawler

crawler = Crawler("downloads")
everything = Crawler("downloads", "project")  # two folders as one
flat = Crawler("downloads", recursive=False)  # not the folders inside it
code = Crawler("project", ignore_dirs=["node_modules", "dist"])
newest = Crawler("downloads", sort_by="date", sort_order="desc")
```

- Nothing is left out unless you say so. `ignore_dirs=DEFAULT_IGNORE_DIRS` leaves out `.git`,
  `node_modules`, `.venv` and the like.
- The folder is read at the first call that needs it. Your own changes through the crawler are kept
  up to date. After another program changed the folder, call `crawler.scan()`.
- Every order ends with the path, so the same folder always gives the same list.

## When something fails

```python
from crawler import Crawler
from crawler import IncompleteError

crawler = Crawler("downloads")
try:
    moved = crawler.move(crawler.find("*.pdf"), "papers")
except FileExistsError as error:
    print(error)  # a name is taken, nothing was moved
except IncompleteError as error:
    moved = error.done  # what worked, as the method would have returned it
    for path, reason in error.failed.items():
        print(path, reason)
```

| Error | Means |
|---|---|
| `FileExistsError` | a name is taken, and nothing was changed |
| `IncompleteError` | some files failed, the others are done |
| `ValueError`, `TypeError` | an argument is wrong; the message names the accepted values |
| `CrawlerError` | the base class of every error of this package, such as `DamagedArchiveError` |

Every method that changes files takes `dry_run=True`: it checks everything, returns what it would
return, and changes nothing.

## Find files

```python
from datetime import date

from crawler import Crawler

crawler = Crawler("downloads")
crawler.find("*.pdf")
crawler.find("invoices/**")  # everything in folders called invoices
crawler.find(name="invoice")  # a part of the name
crawler.find(extensions=["jpg", "tar.gz"])
crawler.find(category=["images", "video"], min_size="10 MB")
crawler.find(modified_after="2024-01-01", modified_before=date(2024, 12, 31))
crawler.find(regex=r"/20\d\d/")  # searched in the whole path
crawler.find(extensions="log", contains="disk full")
crawler.find("*.tmp", write_to="found.txt")
```

- A file must meet every criterion. The result is a list of full paths as text, with `/`.
- `pattern` and `regex` tell upper from lower case, unless you pass `ignore_case=True`. The other
  criteria never do.
- `contains` reads text files only. The text in a Word or PDF file is packed and is not found.
- The categories are `python`, `code`, `data`, `documents`, `spreadsheets`, `presentations`,
  `images`, `audio`, `video`, `archives`, `executables` and `other`.

For a folder with millions of files, `crawler.iter_paths()` yields one path at a time and keeps
none in memory.

## Size, date and type

```python
from crawler import Crawler

crawler = Crawler("downloads", sort_by="size", sort_order="desc")
for info in crawler.file_info(crawler.find(category="documents")):
    print(info.path, info.size, info.modified, info.category)
```

Without files, `file_info()` tells about all of them.

## Properties

This needs [ExifTool](installation.md#exiftool). Property names are those of ExifTool, such as `Author`,
`Title`, `PageCount`, `Model` or `DateTimeOriginal`.

```python
from crawler import Crawler
from crawler import read_properties

crawler = Crawler("downloads")
crawler.find(extensions=["docx", "pdf"], properties={"Author": "*acme*"})
crawler.find(properties={"Model": "*"})  # every file that has this property
for info in crawler.file_info(crawler.find("*.jpg"), properties=["Model"]):
    print(info.path, info.properties.get("Model"))
read_properties(["downloads/a/IMG.jpg"])  # all properties, by path
```

Upper and lower case do not matter. Other criteria are checked first, so
`extensions=` or `category=` beside `properties=` saves much time.

## Inside archives

```python
from crawler import Crawler
from crawler import extract

crawler = Crawler("downloads")
for found in crawler.find_in_archives("*.txt"):
    print(found.archive, found.name, found.size, found.modified)
    extract(found.archive, "texts", members=[found.name])
```

It takes the criteria of `find()` except `contains` and `properties`, and looks into `.zip`, `.tar.gz`,
`.tgz`, `.gz` and `.7z` files. A `.7z` file needs the [extra `7z`](installation.md#extras). An archive inside an archive is not opened.

## Duplicates

```python
from crawler import Crawler

crawler = Crawler("downloads")
for group in crawler.find_duplicates():
    print(group.wasted, group.files, group.extras(keep="newest"))
crawler.find_duplicates("name")  # the same name, whatever the content
crawler.remove_duplicates(keep="oldest", to_trash=True)

phone = Crawler("phone")
phone.remove(phone.find_copies_of("library"))  # what the library has already
```

- Files are duplicates when every byte is the same. Links and empty files are not.
- `keep` is `"oldest"`, `"newest"`, `"first"` or `"last"`, in the order of the crawler.

## Compare two folders

```python
from crawler import Crawler

result = Crawler("project").compare("backup")
result.missing  # not in the backup
result.extra  # only in the backup
result.different  # in both, with other content
result.is_same  # False
```

Paths are relative to the two folders. The content is compared, not the date.

## Move and copy

```python
from crawler import Crawler

crawler = Crawler("downloads")
photos = crawler.find(category="images")
copied = crawler.copy(photos, "photos", if_exists="rename")  # old and new paths
crawler.move(crawler.find(), "sorted", subfolder="{category}", if_exists="skip")
```

| `if_exists` | When the name is taken |
|---|---|
| `"error"` | nothing is moved, and `FileExistsError` is raised |
| `"skip"` | the file stays where it is |
| `"overwrite"` | the existing file is replaced |
| `"rename"` | the new file gets a number: `mail-01.pst` |

Two files of one call never replace each other, not even with `"overwrite"`.

| `subfolder` | Goes to |
|---|---|
| `"{category}"` | `images`, `documents`... |
| `"{folder}"` | the folder the file has below the crawler's folder |
| `"{modified:%Y/%m}"` | `2024/03`, from the date of the file |
| `"{taken:%Y}"` | `2023`, from the date in the photo or video; `undated` without one. Needs ExifTool |
| `"{extension}"` | `.pdf` |

The codes after the colon are those of Python's
[`strftime`](https://docs.python.org/3/library/datetime.html#format-codes).

## Rename

```python
from crawler import Crawler

crawler = Crawler("scans", sort_by="date")
crawler.rename(crawler.find("*.pdf"), "{modified:%Y-%m-%d} scan-{number:03}{extension}")
crawler.rename(crawler.find(), lambda name: name.replace("scan", "page"))
crawler.rename_case(crawler.find(), "snake")  # MyReport.pdf becomes my_report.pdf
```

- A pattern takes the fields of `subfolder`, and `{name}` and `{number}`. The number counts the files
  in the order you give them.
- A function gets the old name and returns the new one.
- `if_exists` works as in `move()`.

## Undo

```python
from crawler import Crawler

crawler = Crawler("downloads")
crawler.move(crawler.find("*.pdf"), "papers")
crawler.undo()
```

`undo()` takes back the last move or rename of this crawler. Copies stay, and files that were deleted or
replaced do not come back.

## Delete

```python
from crawler import Crawler

crawler = Crawler("downloads")
crawler.remove(crawler.find("*.tmp"))  # for good
crawler.remove(crawler.find(category="executables"), to_trash=True)
```

A folder is deleted with everything in it. The crawler's own folder, and folders around it, are refused.
Some network drives have no recycle bin; there, Windows may delete at once.

## Clean

```python
from crawler import Crawler

crawler = Crawler("project")
crawler.clean_cache()  # __pycache__, .pytest_cache, *.pyc, Thumbs.db...
crawler.clean_cache(dir_patterns=["node_modules"], file_patterns=["*.log"])
crawler.remove_empty_dirs()
```

These never enter `.git`, `.hg`, `.svn`, `site-packages` or a Python environment, so cleaning a project does
not break its `.venv`. The same goes for `remove_duplicates()`, `strip()` without files, and `join()`.

## Compress

```python
from crawler import Crawler
from crawler import compress

compress(["project"], "project.zip")  # a whole folder

crawler = Crawler("project", ignore_dirs="__pycache__")
crawler.compress(crawler.find("*.py"), "code.tar.gz")  # what you found
crawler.compress(crawler.find("*.log"), "logs.zip", remove_originals=True)
```

- The name picks the format: `.zip`, `.tar.gz`, `.tgz`, or `.gz` for one file.
- The names in the archive start below the crawler's folder. `compress()` without a crawler uses the
  name of each file or folder, or its place below `root=`.
- `if_exists` is `"error"`, `"overwrite"` or `"rename"`.
- An unfinished archive never appears, even after Ctrl+C.

## Extract

```python
from crawler import extract

extract("downloads/good.zip", "unpacked")
extract("downloads/good.zip", "one", members=["in/one.txt"])
extract("downloads/good.zip", "large", max_size="50 GB")
```

- It reads `.zip`, `.tar.gz`, `.tgz` and `.gz` files, and `.7z` files with the
  [extra `7z`](installation.md#extras). An encrypted `.7z` file is refused, and so are the
  few with a compression that py7zr does not know, such as BCJ2 for programs.
- Existing files stay and are reported in `IncompleteError`, unless `if_exists` says otherwise.
- A file that would land outside the folder is refused with `UnsafePathError`.
- Extracting stops past 16 GB, 100,000 files or a compression of 200 to 1, which stops zip bombs.
  `max_size=` allows more, and `limits=False` anything.

## Python code

```python
from crawler import Crawler

crawler = Crawler("project")
crawler.strip(comments=True, docstrings=False)  # keeps a .bak copy
crawler.strip(crawler.find("m*.py"), format=False, sort_imports=False)
crawler.join("project.txt")  # all text files in one
Crawler.split("project.txt", "restored")
```

`strip()` formats with Black and isort unless you turn it off; that needs the
[extra `python`](installation.md#extras). It gives the changed files back. For source in memory, use
`crawler.python.strip_source()`.

## Tree and statistics

```python
from crawler import Crawler

crawler = Crawler("project")
print(crawler.tree(max_depth=2, show_size=True))
crawler.tree(write_to="tree.md")
summary = crawler.stats()
print(summary.file_count, summary.total_size_human)
for category, tally in summary.by_category.items():
    print(category, tally.count, tally.size)
```

## Recipes

### Back up what changed since the last run

```python
import json
from datetime import datetime
from pathlib import Path

from crawler import Crawler

state = Path("last_run.json")
since = json.loads(state.read_text())["at"] if state.exists() else None
started = datetime.now()
crawler = Crawler("project")
changed = crawler.find(modified_after=since)
if changed:
    crawler.compress(changed, f"backup-{started:%Y%m%d-%H%M%S}.zip")
state.write_text(json.dumps({"at": started.isoformat()}))
```

### Keep a mirror of a folder

```python
from pathlib import Path

from crawler import Crawler

project = Crawler("project")
result = project.compare("backup")
changed = [Path("project", path) for path in result.missing + result.different]
project.copy(changed, "backup", subfolder="{folder}", if_exists="overwrite")
backup = Crawler("backup")
backup.remove([Path("backup", path) for path in result.extra], to_trash=True)
```

### Add the photos of a phone to a library

```python
from crawler import Crawler

phone = Crawler("phone")
known = set(phone.find_copies_of("library"))
new = [path for path in phone.find(category="images") if path not in known]
phone.copy(new, "library", subfolder="{taken:%Y/%m}", if_exists="rename")
```

### Move duplicates away and write down where they were

```python
import csv

from crawler import Crawler

crawler = Crawler("downloads")
extras = []
for group in crawler.find_duplicates():
    extras += group.extras(keep="oldest")
moved = crawler.move(extras, "quarantine", if_exists="rename")
with open("quarantine.csv", "w", newline="", encoding="utf-8") as stream:
    csv.writer(stream).writerows(moved.items())
```

### Keep only the newest backups

```python
from crawler import Crawler

crawler = Crawler("downloads", sort_by="date", sort_order="desc")
crawler.remove(crawler.find("*.zip")[2:])
```

### Unpack every archive of a folder

```python
from pathlib import Path

from crawler import Crawler
from crawler import CrawlerError
from crawler import extract

for archive in Crawler("downloads").find(extensions=["zip", "tar.gz", "gz", "7z"]):
    try:
        extract(archive, Path("unpacked", Path(archive).name))
    except CrawlerError as error:
        print(error)
```

## Progress and logging

- `Crawler("downloads", show_progress=True)` draws a meter for long work. `compress()`, `extract()` and
  `read_properties()` take `show_progress` too.
- Ctrl+C is safe: files are written under a temporary name and moved into place when they are complete.
- Each change is logged with the standard `logging` module. Nothing is shown until you turn it on:

```python
import logging

logging.basicConfig(level=logging.INFO)
```

## Helpers for other programs

```python
from pathlib import Path

from crawler.archives import iter_archive_members
from crawler.names import UniqueNames, safe_filename, slugify
from crawler.tools import atomic_path, hash_file, human_size

safe_filename("a:b?.txt")  # "a_b_.txt"
slugify("Crème Brûlée 2024")  # "creme-brulee-2024"
human_size(1536)  # "1.5 KB"
UniqueNames("downloads").reserve("film.mp4")  # "film-01.mp4"
hash_file("downloads/film.mp4")

with atomic_path(Path("report.txt")) as temporary:
    temporary.write_text("complete or not there at all")

for member, reader in iter_archive_members("downloads/good.zip"):
    if reader is not None:  # None when Python cannot unpack the member
        print(member.name, len(reader.read()))
```

[API reference](api-reference.md#helper-modules) lists them all.
