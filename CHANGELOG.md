# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/).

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

