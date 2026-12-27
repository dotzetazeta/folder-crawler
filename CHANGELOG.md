# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/).

## [2.1.0] - 2026-12-27

`.7z` files can be searched and unpacked, and the code has a folder for each task. Scripts and commands of 2.0 keep
working.

### Added

- `extract()`, `find_in_archives()`, `find --inside-archives` and `crawler.archives.iter_archive_members()` read `.7z`
  files, with the new extra `7z`, which installs [py7zr](https://pypi.org/project/py7zr/). Archives with full paths
  as names can be read too. `.7z` files are not written.
- `iter_archive_members(only=...)` yields only the members named, and unpacks a `.7z` file no further than they need.
- The extra `all` installs all others: `pip install "folder-crawler[all]"`.

### Changed

- The code has one folder for each task, and each folder has a short guide in its `__init__.py`. Nothing changes for
  scripts and commands: `crawler`, `crawler.archives`, `crawler.names`, `crawler.python` and `crawler.tools` offer
  the same names as before.
- `find_in_archives()` names each `.7z` file in `IncompleteError` when the extra `7z` is missing. Before, it passed
  them over without a word.

### Fixed

- A link that points to itself no longer hides the other files of its folder. `find()` and everything that uses its
  list, such as `compress()` and `find_duplicates()`, left out some of them and only logged a warning. With
  `follow_symlinks=True`, `tree()` and `clean_cache()` stopped with an error.

## [2.0.0] - 2026-12-23

One object, `Crawler`, with plain options instead of helper objects, and errors that name each
file that failed. Names from version 1 are gone; the tables below say what to write instead.
maildepot 1.1 works with this version unchanged.

### Added

- `find()` searches text in files (`contains=`) and file properties (`properties=`), which needs
  ExifTool. `file_info()` and `read_properties()` return them.
- `find_in_archives()` and `find --inside-archives` search inside zip, tar.gz and gz files.
- `Crawler.compress()` packs the files you found and can delete the originals after checking the
  archive (`remove_originals=True`).
- `move()` and `copy()` sort into subfolders by date, category or folder (`subfolder=`), and `rename()`
  takes a pattern such as `"{modified:%Y-%m-%d} scan-{number:03}{extension}"`.
- `undo()` and `crawler undo` take back moves and renames.
- `remove(to_trash=True)` and `--to-trash` use the recycle bin.
- `compare()` and `crawler compare` show how two folders differ.
- `find_copies_of()` and `dedupe --copies-of` find what another folder has already.
- `Crawler("a", "b")` works on several folders, and `--root` can be repeated.
- `remove_duplicates(keep="oldest")`, `"newest"`; `DuplicateGroup.wasted` and `.extras()`.
- `find --format csv` and `json`, `--show-property`; `dedupe --extras`; `extract --member` and
  `--max-size`.

### Changed

- When some files fail, the others go on, and `IncompleteError` tells what was done and what failed.
  Before, failures were only logged.
- A taken name raises `FileExistsError` before anything is moved. Before, the file was skipped.
- `extract()` and `split()` report files that exist. Before, they left them out without a word.
- `strip()` keeps the layout of the rest of the file when it does not format, and its line
  endings. A second run no longer replaces the backup of the first one.
- Black and isort are no longer installed; `pip install "folder-crawler[python]"` adds them. The
  import takes less than half the time.
- `split()` restores a bundle whose line endings Git or an editor changed, and raises
  `BundleFormatError` for a file that is no bundle.
- Send2Trash is a new dependency.
- The duplicate that stays is the oldest file, not the first by name.

### Removed

- `Crawler.file_paths` and `Crawler.failures`.
- Building blocks that nothing outside the package used, among them `TreeRenderer`, `ProtectedPaths`,
  `CacheItems`, `find_cache_items`, `find_duplicate_groups`, `join_files` and `iter_bundled_files`.

### New names in Python

| Version 1 | Version 2 |
|---|---|
| `Crawler(path, ScanOptions(ignore_dirs=[...]))` | `Crawler(path, ignore_dirs=[...])` |
| `crawler.scan(); crawler.file_paths` | `crawler.find()` |
| `crawler.find(FileFilter(category="images"))` | `crawler.find(category="images")` |
| `FileFilter(glob="*.pdf")` | `crawler.find("*.pdf")` |
| `move(files, to, overwrite=True)` | `move(files, to, if_exists="overwrite")` |
| `move(files, to, unique_names=True)` | `move(files, to, if_exists="rename")` |
| `move(files, to)`, which skipped taken names | `move(files, to, if_exists="skip")` |
| `batch_rename(files, "a", "b")` | `rename(files, lambda name: name.replace("a", "b"))` |
| `find_duplicates(remove=True)` | `remove_duplicates(keep="first")` |
| `clear_cache()` | `clean_cache()` |
| `strip_comments_and_docstrings(options=StripOptions(...))` | `strip(comments=, docstrings=, sort_imports=, format=)` |
| `build_tree_lines()`, `write_tree(file)` | `tree()`, `tree(write_to=file)` |
| `crawler.compress(archive, files)` | `crawler.compress(files, archive)` |
| `crawler.compress(archive)` | `crawler.compress(crawler.find(), archive)` |
| `join_package(file)`, `split_package(file, to)`, `split_bundle(file, to)` | `join(file)`, `Crawler.split(file, to)` |
| `compress_zip()`, `compress_tar_gz()`, `extract_zip()`, `extract_tar_gz()` | `compress()`, `extract()` |
| `compress_gz(file)`, `decompress_gz(file)` | `compress([file], "name.gz")`, `extract("name.gz")` |
| `crawler.root_path`, `crawler.sort_paths(...)` | `crawler.roots`, `Crawler(path, sort_by=..., sort_order=...)` |
| `camel_to_snake(text)`, `snake_to_camel(text)` | `crawler.names.convert_case(text, "snake")` |
| `strip_source(text, StripOptions(...))` | `crawler.python.strip_source(text, ...)` |

`ExtractionLimits`, `iter_archive_members`, `safe_filename`, `UniqueNames`, `atomic_path`, `human_size`,
`iter_paths`, `normalize_path` and the like are in `crawler.archives`, `crawler.names` and
`crawler.tools`. `iter_paths` takes keywords instead of `ScanOptions`.

### New names on the command line

| Version 1 | Version 2 |
|---|---|
| `find --glob "*.pdf"` | `find "*.pdf"` |
| `--overwrite`, `--unique-names` | `--if-exists overwrite`, `--if-exists rename` |
| `rename OLD NEW FILE` | `rename FILE --replace OLD NEW` |
| `rename --regex OLD NEW FILE` | `rename FILE --replace OLD NEW --replace-regex` |
| `find --rename OLD NEW` | `find --replace OLD NEW` |
| `tree --to-file FILE` | `tree --write-to FILE` |
| `split --out DIR` | `split --to DIR` |
| `join --exclude-dir NAME` | `join --ignore-dir NAME` |
| `strip --no-black --no-isort` | `strip --no-format --no-sort-imports` |

## [1.3.3] - 2026-12-23

Fixes for calls that could lose files, and for failures that went unnoticed.

### Fixed

- `remove("ab.txt")`, a string instead of a list, deleted the current directory. Every
  method and function that expects a list of paths now raises `TypeError` for a single
  one, and `ValueError` for an empty path. Where names are expected (`extensions`,
  `ignore_dirs`, patterns), a string is one name.
- `remove` refuses the root of the crawler and the directories around it.
- `find_duplicates(remove=True)` could keep a link and delete the file it points to.
  Symbolic links, hard links and paths through a linked directory are no duplicates now.
- `find_duplicates("name", remove=True)` and `dedupe --by name --remove` deleted files
  with different content. They are refused now.
- `move` and `copy` with `overwrite=True` let two files of one call replace each other.
  The second one now stays where it is.
- `--compress ARCHIVE ... --remove` deleted the new archive and kept the files. It is
  refused now.
- `compress` stored two files under one name. It raises `ValueError` now.
- `FileFilter(extensions=[])` matched every file. It raises `ValueError` now.
- `move`, `copy`, `rename`, `rename-case`, `remove`, `clean-cache` and `dedupe` exit
  with status 1 when a path failed.
- `compress ARCHIVE` in a scheduled task packs the root, as on a terminal, and exits with
  status 1 when a pipe brings no path. Before, it made no archive and exited with 0.
- A dry run of `move`, `copy` and the renames finds the same clashes and missing files as
  the real run.
- `rename --overwrite` and `rename-case --overwrite` were ignored.
- `modified_before="2024-01-01"` includes that day. Dates with a time zone and `date`
  objects work.
- `extensions=["tar.gz"]` finds `.tar.gz` files.
- `extract("log.gz", "out")` writes into the directory `out`, as for the other formats,
  and `.gz` files are held to the extraction limits.
- Damaged archives raise `DamagedArchiveError`, and a wrong `--regex` a `ValueError`,
  instead of ending the command with a traceback.
- `file_paths` stays correct after a directory was moved or copied and after a file was
  replaced.
- Files dated before 1980 can be packed into a zip.
- Copying a directory into itself fails with a reason instead of a `RecursionError`.
- `strip` keeps a first line such as `#!/usr/bin/env python`.
- `join` and `split` keep Windows line endings, and files that contain the markers of a
  bundle.
- `rename` refuses new names that are empty or contain a `/`.

### Added

- `Crawler.failures`: what the last change could not process, with the reasons.
- `overwrite` for `batch_rename` and `rename_case`, `limits` for `decompress_gz`.

## [1.3.2] - 2026-12-08

### Fixed

- Paths with the same sort value, such as `2019/outlook.pst` and `2020/Outlook.PST`
  sorted by name, now sort by their path next, so the order is the same on every
  system instead of the order the file system lists them in. Before, `find` and
  `scan` could order them differently on Linux, and `--unique-names` could then keep
  a different file's name.

### Changed

- Tests now cover 99% of the code, up from 93%: failed copies, moves and deletes,
  folders that cannot be read, the printed output of every command,
  `python -m crawler`, and damaged, encrypted and unusual archives. The new tests
  fake failures with `monkeypatch`, so they run the same on every system.

## [1.3.1] - 2026-12-07

### Changed

- Published on PyPI as `folder-crawler` (`pip install folder-crawler`), since the name
  `crawler` is taken there. The command and the import name stay `crawler`.
- The README has badges, an install from PyPI and shorter paragraphs.
- GitHub workflows for tests on Windows, macOS and Linux, coverage, OpenSSF Scorecard
  and publishing to PyPI.

## [1.3.0] - 2026-12-07

### Added

- `find --glob` takes a pattern for the path when it holds a `/`: `"old/Temp/*"`
  matches the files right in any `old/Temp` directory, `"old/Temp/**"` every file
  below one, and `"D:/Backups/*/a.txt"` is matched against the whole path. `*` and `?`
  stay within a directory, `**` crosses directories (`FileFilter.glob`).
- `find --ignore-case` (`-i`) and `FileFilter.ignore_case`: match `--glob` and
  `--regex` without regard to case, as Windows does for names.

## [1.2.0] - 2026-12-06

### Added

- Zip members packed with Deflate64 (compression method 9), which Windows Explorer
  writes for large zip files, are read by `iter_archive_members` and unpacked by
  `extract` when the optional `inflate64` package is installed
  (`pip install folder-crawler[deflate64]`). The CRC of each such member is checked.

## [1.1.1] - 2026-12-06

### Fixed

- `iter_archive_members` and `extract` no longer stop with `NotImplementedError: That
  compression method is not supported` on a zip member packed with a method Python
  cannot unpack, such as Deflate64, which Windows uses for large zip files. The member
  is yielded without a reader (and skipped with a warning by `extract`), and the rest
  of the archive is read.

### Added

- `ArchiveMember.reason`: why a member has no reader (encrypted, unsupported
  compression, or a link or special file).

## [1.1.0] - 2026-12-05

### Added

- `Crawler.copy(files, destination, *, overwrite=False, unique_names=False,
  dry_run=False)`, the `copy [FILE...] --to DIR` command and the `--copy-to DIR` chain
  step. Copies keep modification times and are written under a temporary name first;
  existing targets are skipped unless `overwrite` or `unique_names` is given.
- `Crawler.move(..., unique_names=True)`, `copy(..., unique_names=True)` and the
  `--unique-names` option (on `move`, `copy` and every command with chain steps, for
  `--move-to` and `--copy-to`): a file whose name is taken in the destination is moved
  or copied under the first free numbered name (`mail.pst`, `mail-01.pst`,
  `mail-02.pst`, ...) instead of being skipped, so nothing is skipped or replaced.
  Names are compared without regard to case. It cannot be combined with `overwrite`.
- `UniqueNames(directory)`, the public helper behind it: `reserve(name)` returns a name
  that is free in `directory`, counting names reserved earlier, so dry runs plan the
  same names as real runs.
- `examples/move_mailboxes.py`: moves, or with `--copy` copies, every `.pst` and `.ost`
  file below a folder into one folder with unique names.

## [1.0.0] - 2026-11-22

### Added

- First release: a fast, low-memory file crawler with a library API and the `crawler`
  command.
- Commands `tree`, `find`, `stats`, `clean-cache`, `dedupe`, `remove-empty-dirs`,
  `move`, `remove`, `rename`, `rename-case`, `strip`, `join`, `split`, `compress` and
  `extract`, each changing command with `--dry-run`.
- Command options can go anywhere on the line, and commands can be chained with shell
  pipes or in a single call.

