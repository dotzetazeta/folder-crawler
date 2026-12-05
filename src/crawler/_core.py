"""The `Crawler` class: scan a directory tree once, then work on the files found."""

from __future__ import annotations

import dataclasses
import logging
import os
import posixpath
import re
import shutil
from collections.abc import Callable
from collections.abc import Iterable
from collections.abc import Iterator
from pathlib import Path
from pathlib import PurePosixPath
from typing import Literal

from crawler._atomic import atomic_path
from crawler._atomic import write_text_atomic
from crawler._bundle import join_files
from crawler._bundle import split_bundle
from crawler._categories import categorize
from crawler._categories import normalize_extensions
from crawler._cleaning import delete_path
from crawler._cleaning import find_cache_items
from crawler._compression import compress
from crawler._defaults import DEFAULT_CACHE_DIR_PATTERNS
from crawler._defaults import DEFAULT_CACHE_FILE_PATTERNS
from crawler._duplicates import DuplicateBy
from crawler._duplicates import DuplicateGroup
from crawler._duplicates import KeepWhich
from crawler._duplicates import find_duplicate_groups
from crawler._duplicates import redundant_files
from crawler._filenames import UniqueNames
from crawler._filtering import FileFilter
from crawler._naming import NameCase
from crawler._naming import convert_case
from crawler._progress import ProgressMeter
from crawler._protection import ProtectedPaths
from crawler._python_source import SOURCE_ERRORS
from crawler._python_source import StripOptions
from crawler._python_source import strip_source
from crawler._scanning import ScanOptions
from crawler._scanning import is_empty_directory
from crawler._scanning import iter_directories
from crawler._scanning import iter_paths
from crawler._scanning import normalize_path
from crawler._sorting import SortBy
from crawler._sorting import SortOrder
from crawler._sorting import sort_paths
from crawler._sorting import validate_sort_options
from crawler._summary import Summary
from crawler._summary import summarize
from crawler._tree import TreeRenderer

__all__ = ["DEFAULT_BUNDLE_EXTRA_FILES", "Crawler"]

logger = logging.getLogger(__name__)

DEFAULT_BUNDLE_EXTRA_FILES: tuple[str, ...] = (
    "pyproject.toml",
    "setup.py",
    "setup.cfg",
    "requirements.txt",
    "README.md",
)

PathInput = str | os.PathLike[str]
_Action = Literal["move", "copy", "rename"]

_ACTION_TITLES: dict[str, str] = {
    "move": "Moving",
    "copy": "Copying",
    "rename": "Renaming",
}


class Crawler:
    """Scan a directory once and work on the files it found.

    `scan()` fills `file_paths` with every file below `root`, hidden files
    included; pass `scan_options` to ignore directories or to stay at the top
    level. `find`, `find_duplicates`, `stats`, `group_by_category`, `compress`
    and `join_package` read that list and call `scan()` themselves the first
    time. `move`, `remove`, `batch_rename`, `rename_case` and `clear_cache` keep
    the list in step with the disk, even when they are interrupted. Call `scan()`
    again to pick up changes made by anything else.

    Bulk changes never touch version control data or Python environments (see
    `PROTECTED_DIR_NAMES` and `ENVIRONMENT_MARKERS`). With `show_progress`, long
    operations show a progress meter on standard error.
    """

    def __init__(
        self,
        root: PathInput | None = None,
        *,
        scan_options: ScanOptions | None = None,
        sort_by: SortBy = "name",
        sort_order: SortOrder = "asc",
        show_progress: bool = False,
    ) -> None:
        start = Path.cwd() if root is None else Path(root).expanduser()
        self.root = start.resolve()
        if not self.root.exists():
            raise FileNotFoundError(f"Root path does not exist: {self.root}")
        if not self.root.is_dir():
            raise NotADirectoryError(f"Root path is not a directory: {self.root}")
        validate_sort_options(sort_by, sort_order)

        self.scan_options = scan_options if scan_options is not None else ScanOptions()
        self.sort_by: SortBy = sort_by
        self.sort_order: SortOrder = sort_order
        self.show_progress = show_progress
        self.file_paths: list[str] = []
        self._is_scanned = False

    def __repr__(self) -> str:
        return (
            f"Crawler(root={self.root.as_posix()!r}, "
            f"scan_options={self.scan_options!r}, sort_by={self.sort_by!r}, "
            f"sort_order={self.sort_order!r})"
        )

    @property
    def root_path(self) -> str:
        """Return the root as a posix-style string."""
        return self.root.as_posix()

    def scan(self) -> list[str]:
        """Find every file below the root and store the sorted paths in `file_paths`.

        If the scan is interrupted, `file_paths` keeps its previous content.
        """
        found: list[str] = []
        with self._meter("Scanning") as meter:
            for path in self.iter_paths():
                found.append(path)
                meter.advance()
        self.file_paths = self.sort_paths(found)
        self._is_scanned = True
        return self.file_paths

    def iter_paths(
        self, start: PathInput | None = None, *, include_dirs: bool = False
    ) -> Iterator[str]:
        """Lazily yield posix-style paths below `start` (the root by default)."""
        origin = self.root_path if start is None else normalize_path(start)
        return iter_paths(origin, self.scan_options, include_dirs=include_dirs)

    def sort_paths(
        self,
        paths: Iterable[str],
        sort_by: SortBy | None = None,
        sort_order: SortOrder | None = None,
    ) -> list[str]:
        """Return `paths` sorted with this crawler's settings unless overridden."""
        return sort_paths(paths, sort_by or self.sort_by, sort_order or self.sort_order)

    def group_by_category(self) -> dict[str, list[str]]:
        """Return the scanned files grouped by category, such as `images`."""
        groups: dict[str, list[str]] = {}
        for path in self._scanned_paths():
            groups.setdefault(categorize(path), []).append(path)
        return groups

    def find(
        self, filters: FileFilter | None = None, *, write_to: PathInput | None = None
    ) -> list[str]:
        """Return the scanned files that match `filters`, or every file without them.

        With `write_to`, the results are also written to that file, one per line.
        """
        if filters is None:
            results = list(self._scanned_paths())
        else:
            results = self._match(filters, self._scanned_paths())
        results = self.sort_paths(results)

        if write_to is not None:
            output_path = Path(normalize_path(write_to))
            write_text_atomic(output_path, "".join(f"{path}\n" for path in results))
            logger.info("Search results written to %s", output_path.as_posix())
        return results

    def find_duplicates(
        self,
        by: DuplicateBy = "content",
        *,
        remove: bool = False,
        keep: KeepWhich = "first",
        dry_run: bool = False,
    ) -> list[DuplicateGroup]:
        """Return groups of duplicate files, by `"content"` or by `"name"`.

        With `remove`, all but one file of each group are deleted. `keep` picks
        the survivor, the first or last file of the group in this crawler's sort
        order. Files in version control data or Python environments are never
        deleted and never cause another copy to be deleted.
        """
        files = self.sort_paths(self._scanned_paths())
        groups = find_duplicate_groups(files, by, show_progress=self.show_progress)
        if remove:
            self.remove(self._removable_duplicates(groups, keep), dry_run=dry_run)
        return groups

    def move(
        self,
        files: Iterable[PathInput],
        destination: PathInput,
        *,
        overwrite: bool = False,
        unique_names: bool = False,
        dry_run: bool = False,
    ) -> list[str]:
        """Move files into `destination`, which is created when missing.

        A file is skipped when the target exists, unless `overwrite` is true,
        which replaces the target, or `unique_names` is true, which gives the
        moved file the first free numbered name (`mail.pst` becomes
        `mail-01.pst`, then `mail-02.pst`). With `unique_names` nothing is ever
        skipped or replaced. Return the new paths.
        """
        return self._transfer(
            files,
            destination,
            overwrite=overwrite,
            unique_names=unique_names,
            dry_run=dry_run,
            action="move",
        )

    def copy(
        self,
        files: Iterable[PathInput],
        destination: PathInput,
        *,
        overwrite: bool = False,
        unique_names: bool = False,
        dry_run: bool = False,
    ) -> list[str]:
        """Copy files into `destination`, which is created when missing.

        The copies keep their modification times. Each file is copied to a
        temporary name first and renamed once complete, so an interrupted copy
        never leaves a partial file. Directories are copied with their contents.
        A file is skipped when the target exists, unless `overwrite` is true,
        which replaces the target, or `unique_names` is true, which gives the
        copy the first free numbered name (`mail.pst` becomes `mail-01.pst`).
        Return the paths of the copies.
        """
        return self._transfer(
            files,
            destination,
            overwrite=overwrite,
            unique_names=unique_names,
            dry_run=dry_run,
            action="copy",
        )

    def remove(self, files: Iterable[PathInput], *, dry_run: bool = False) -> list[str]:
        """Permanently delete files or directory trees.

        Return the paths that were removed, or would be with `dry_run`.
        """
        targets = _normalized(files)
        removed: list[str] = []
        removed_dirs: list[str] = []
        verb = "Would remove" if dry_run else "Removing"
        try:
            with self._meter("Removing", total=len(targets)) as meter:
                for path in meter.track(targets):
                    if not os.path.lexists(path):
                        logger.warning("Skipping (missing): %s", path)
                        continue
                    is_directory = Path(path).is_dir() and not Path(path).is_symlink()
                    logger.info("%s %s", verb, path)
                    if not dry_run and not _delete(path):
                        continue
                    removed.append(path)
                    if is_directory:
                        removed_dirs.append(path)
        finally:
            if not dry_run:
                self._forget(removed, directories=removed_dirs)
        return removed

    def clear_cache(
        self,
        *,
        dir_patterns: Iterable[str] = DEFAULT_CACHE_DIR_PATTERNS,
        file_patterns: Iterable[str] = DEFAULT_CACHE_FILE_PATTERNS,
        dry_run: bool = False,
    ) -> list[str]:
        """Remove cache directories and junk files below the root.

        Version control data and Python environments are never entered, so a
        virtual environment keeps working after the cleanup. Return the paths
        that were removed, or would be with `dry_run`.
        """
        items = find_cache_items(
            self.root_path,
            dir_patterns,
            file_patterns,
            self.scan_options,
            show_progress=self.show_progress,
        )
        removed = self.remove(items.directories + items.files, dry_run=dry_run)
        outcome = "would be removed" if dry_run else "removed"
        logger.info("Cache cleanup: %d item(s) %s", len(removed), outcome)
        return removed

    def remove_empty_dirs(self, *, dry_run: bool = False) -> list[str]:
        """Remove empty directories below the root, deepest first.

        Directories that only held empty directories are removed too. Version
        control data and Python environments are left alone.
        """
        if ProtectedPaths().contains_dir(self.root_path):
            logger.warning("Not cleaning %s, it is a protected directory", self.root)
            return []

        options = dataclasses.replace(self.scan_options, skip_protected=True)
        directories = iter_directories(self.root_path, options)
        deepest_first = sorted(directories, key=_depth, reverse=True)
        removed: list[str] = []
        removed_set: set[str] = set()
        verb = "Would remove" if dry_run else "Removing"
        for directory in deepest_first:
            if not is_empty_directory(directory, ignoring=removed_set):
                continue
            logger.info("%s empty directory %s", verb, directory)
            if not dry_run and not _remove_directory(directory):
                continue
            removed.append(directory)
            removed_set.add(directory)
        return removed

    def batch_rename(
        self,
        files: Iterable[PathInput],
        pattern: str,
        replacement: str,
        *,
        regex: bool = False,
        dry_run: bool = False,
    ) -> list[tuple[str, str]]:
        """Rename files by replacing `pattern` with `replacement` in their names.

        A file is skipped when the new name already exists. Return the
        `(old_path, new_path)` pairs.
        """
        compiled = re.compile(pattern) if regex else None

        def new_name(name: str) -> str:
            if compiled is not None:
                return compiled.sub(replacement, name)
            return name.replace(pattern, replacement)

        return self._rename(files, new_name, dry_run=dry_run)

    def rename_case(
        self, files: Iterable[PathInput], case: NameCase, *, dry_run: bool = False
    ) -> list[tuple[str, str]]:
        """Rename files to the `"snake"`, `"camel"` or `"pascal"` case.

        Only the name before the extension changes: `myReport.PDF` becomes
        `my_report.PDF`. Return the `(old_path, new_path)` pairs.
        """

        def new_name(name: str) -> str:
            current = PurePosixPath(name)
            return f"{convert_case(current.stem, case)}{current.suffix}"

        return self._rename(files, new_name, dry_run=dry_run)

    def build_tree_lines(
        self,
        *,
        max_depth: int | None = None,
        show_hidden: bool = True,
        show_size: bool = False,
    ) -> list[str]:
        """Return the directory tree as plain-text lines."""
        renderer = TreeRenderer(
            root=self.root_path,
            options=self.scan_options,
            max_depth=max_depth if self.scan_options.recursive else 1,
            show_hidden=show_hidden,
            show_size=show_size,
            sort_by=self.sort_by,
            sort_order=self.sort_order,
        )
        return renderer.render()

    def write_tree(
        self,
        output_file: PathInput,
        *,
        max_depth: int | None = None,
        show_hidden: bool = True,
        show_size: bool = False,
    ) -> list[str]:
        """Write the directory tree to a Markdown file as a fenced code block.

        Return the tree lines.
        """
        lines = self.build_tree_lines(
            max_depth=max_depth, show_hidden=show_hidden, show_size=show_size
        )
        body = "\n".join(lines)
        content = f"# Directory tree of `{self.root_path}`\n\n```\n{body}\n```\n"
        output_path = Path(normalize_path(output_file))
        write_text_atomic(output_path, content)
        logger.info("Tree written to %s", output_path.as_posix())
        return lines

    def stats(self) -> Summary:
        """Return the file count, total size, and breakdowns by type."""
        return summarize(
            self.root_path, self._scanned_paths(), show_progress=self.show_progress
        )

    def strip_comments_and_docstrings(
        self,
        files: Iterable[PathInput] | None = None,
        *,
        options: StripOptions | None = None,
        backup_suffix: str | None = ".bak",
        dry_run: bool = False,
    ) -> list[str]:
        """Strip comments and docstrings from Python files in place, then format them.

        Without `files`, every scanned `.py` file outside version control data and
        Python environments is processed. Files that are not valid Python are
        skipped. A copy of each changed file is kept next to it, with
        `backup_suffix` appended, unless that is `None`. Return the files that
        were changed, or would be with `dry_run`.
        """
        if files is None:
            python_files = FileFilter(extensions=[".py"])
            targets = self._match(python_files, self._unprotected_paths())
        else:
            targets = _normalized(files)

        changed: list[str] = []
        with self._meter("Stripping", total=len(targets)) as meter:
            for path in meter.track(targets):
                is_changed = _strip_file(
                    path, options, backup_suffix=backup_suffix, dry_run=dry_run
                )
                if is_changed:
                    changed.append(path)
        return changed

    def join_package(
        self,
        output_file: PathInput,
        *,
        include_extensions: Iterable[str] | None = None,
        extra_files: Iterable[str] = DEFAULT_BUNDLE_EXTRA_FILES,
        exclude_dirs: Iterable[str] = (),
    ) -> str:
        """Concatenate scanned text files into `output_file`.

        Without `include_extensions`, every text file is bundled. Otherwise only
        files with those extensions, plus the files named in `extra_files`, are
        bundled. Binary files, files below `exclude_dirs`, version control data
        and Python environments are always left out. `split_package` rebuilds
        the files. Return the bundle path.
        """
        extensions = normalize_extensions(include_extensions)
        extra_names = frozenset(extra_files)
        excluded_dirs = frozenset(exclude_dirs)

        selected: list[str] = []
        for path in self._unprotected_paths():
            relative = PurePosixPath(path).relative_to(self.root_path)
            if excluded_dirs.intersection(relative.parts[:-1]):
                continue
            is_listed = relative.suffix.lower() in (extensions or ())
            if extensions is None or is_listed or relative.name in extra_names:
                selected.append(path)

        join_files(
            self.root_path,
            sorted(selected),
            output_file,
            show_progress=self.show_progress,
        )
        return normalize_path(output_file)

    @staticmethod
    def split_package(
        bundle_file: PathInput, output_dir: PathInput, *, overwrite: bool = False
    ) -> list[str]:
        """Recreate the files of a bundle made by `join_package` below `output_dir`."""
        return split_bundle(bundle_file, output_dir, overwrite=overwrite)

    def compress(
        self,
        archive: PathInput,
        files: Iterable[PathInput] | None = None,
        *,
        overwrite: bool = False,
    ) -> str:
        """Compress files into a zip or tar.gz archive, keeping their layout.

        Without `files`, every scanned file is included. Member names are
        relative to the root, so the files must lie below it. Return the archive
        path.
        """
        sources = self._scanned_paths() if files is None else _normalized(files)
        return compress(
            sources,
            archive,
            root=self.root_path,
            overwrite=overwrite,
            show_progress=self.show_progress,
        )

    def _meter(self, description: str, *, total: int | None = None) -> ProgressMeter:
        return ProgressMeter(description, total=total, enabled=self.show_progress)

    def _scanned_paths(self) -> list[str]:
        if not self._is_scanned:
            self.scan()
        return self.file_paths

    def _unprotected_paths(self) -> list[str]:
        protected = ProtectedPaths()
        paths = self._scanned_paths()
        return [path for path in paths if not protected.contains_file(path)]

    def _match(self, filters: FileFilter, paths: list[str]) -> list[str]:
        if not filters.needs_stat:
            return [path for path in paths if filters.matches(path)]
        with self._meter("Filtering", total=len(paths)) as meter:
            return [path for path in meter.track(paths) if filters.matches(path)]

    @staticmethod
    def _removable_duplicates(
        groups: Iterable[DuplicateGroup], keep: KeepWhich
    ) -> list[str]:
        protected = ProtectedPaths()
        removable: list[str] = []
        for group in groups:
            files = [path for path in group.files if not protected.contains_file(path)]
            if len(files) < 2:
                continue
            candidates = DuplicateGroup(key=group.key, size=group.size, files=files)
            removable.extend(redundant_files(candidates, keep))
        return removable

    def _rename(
        self,
        files: Iterable[PathInput],
        new_name: Callable[[str], str],
        *,
        dry_run: bool,
    ) -> list[tuple[str, str]]:
        renames: list[tuple[str, str]] = []
        for source in _normalized(files):
            directory, name = posixpath.split(source)
            target_name = new_name(name)
            if target_name != name:
                renames.append((source, posixpath.join(directory, target_name)))
        return self._relocate(
            renames, overwrite=False, dry_run=dry_run, action="rename"
        )

    def _transfer(
        self,
        files: Iterable[PathInput],
        destination: PathInput,
        *,
        overwrite: bool,
        unique_names: bool,
        dry_run: bool,
        action: _Action,
    ) -> list[str]:
        """Move or copy files into `destination`; return the new paths."""
        if overwrite and unique_names:
            raise ValueError("overwrite and unique_names cannot be used together")
        destination_dir = Path(destination).expanduser().resolve()
        if not dry_run:
            destination_dir.mkdir(parents=True, exist_ok=True)

        names: UniqueNames | None = None
        if unique_names:
            names = UniqueNames(destination_dir.as_posix())
        pairs: list[tuple[str, str]] = []
        for source in _normalized(files):
            directory, name = posixpath.split(source)
            # A file moved into its own directory stays as it is; a copy there
            # needs a new name like any other.
            keeps_place = action == "move" and _same_directory(
                directory, destination_dir
            )
            if names is not None and not keeps_place:
                name = names.reserve(name)
            target = destination_dir / name
            pairs.append((source, target.as_posix()))

        done = self._relocate(
            pairs, overwrite=overwrite, dry_run=dry_run, action=action, names=names
        )
        return [target for _, target in done]

    def _relocate(
        self,
        pairs: list[tuple[str, str]],
        *,
        overwrite: bool,
        dry_run: bool,
        action: _Action,
        names: UniqueNames | None = None,
    ) -> list[tuple[str, str]]:
        """Move or copy each `(source, target)` pair and keep `file_paths` in step.

        With `names`, a target that appeared since it was planned gets the next
        free name instead of being skipped. `file_paths` is updated for the pairs
        that were done even when the loop is interrupted.
        """
        done: list[tuple[str, str]] = []
        title = _ACTION_TITLES[action]
        try:
            with self._meter(title, total=len(pairs)) as meter:
                for source, planned in meter.track(pairs):
                    target = planned
                    if names is not None and _is_blocked(
                        source, target, overwrite=False, action=action
                    ):
                        name = names.reserve(posixpath.basename(source))
                        target = posixpath.join(posixpath.dirname(planned), name)
                    if _is_blocked(source, target, overwrite=overwrite, action=action):
                        logger.warning("Skipping (exists): %s", target)
                        continue
                    verb = f"Would {action}" if dry_run else title
                    logger.info("%s %s -> %s", verb, source, target)
                    if not dry_run and not _carry_out(action, source, target):
                        continue
                    done.append((source, target))
        finally:
            if not dry_run:
                if action != "copy":
                    self._forget(source for source, _ in done)
                self._remember(target for _, target in done)
        return done

    def _forget(self, removed: Iterable[str], directories: Iterable[str] = ()) -> None:
        """Drop removed paths, and everything below removed directories."""
        if not self._is_scanned:
            return
        gone = set(removed)
        prefixes = tuple(f"{directory}/" for directory in directories)
        kept: list[str] = []
        for path in self.file_paths:
            if path not in gone and not path.startswith(prefixes):
                kept.append(path)
        self.file_paths = kept

    def _remember(self, added: Iterable[str]) -> None:
        """Add new paths that landed below the root to `file_paths`."""
        if not self._is_scanned:
            return
        root_prefix = f"{self.root_path.rstrip('/')}/"
        for path in added:
            if path.startswith(root_prefix):
                self.file_paths.append(path)


def _normalized(files: Iterable[PathInput]) -> list[str]:
    return [normalize_path(path) for path in files]


def _same_directory(directory: str, other: Path) -> bool:
    """Return whether the posix-style `directory` is the directory `other`."""
    try:
        return Path(directory).samefile(other)
    except OSError:
        return False


def _depth(path: str) -> int:
    return path.count("/")


def _is_blocked(source: str, target: str, *, overwrite: bool, action: _Action) -> bool:
    """Return whether an existing `target` prevents moving `source` there."""
    if overwrite or not os.path.lexists(target):
        return False
    if action == "copy":
        return True
    # On case-insensitive file systems a case-only rename points at itself.
    try:
        return not Path(source).samefile(target)
    except OSError:
        return True


def _carry_out(action: _Action, source: str, target: str) -> bool:
    if action == "copy":
        return _copy(source, target)
    return _move(source, target)


def _copy(source: str, target: str) -> bool:
    try:
        if Path(source).is_dir() and not Path(source).is_symlink():
            shutil.copytree(source, target, symlinks=True)
        else:
            with atomic_path(Path(target)) as temporary:
                shutil.copy2(source, temporary)
    except OSError as exc:
        logger.warning("Could not copy %s (%s)", source, exc)
        return False
    return True


def _move(source: str, target: str) -> bool:
    try:
        shutil.move(source, target)
    except OSError as exc:
        logger.warning("Could not move %s (%s)", source, exc)
        return False
    return True


def _delete(path: str) -> bool:
    try:
        delete_path(path)
    except OSError as exc:
        logger.warning("Could not remove %s (%s)", path, exc)
        return False
    return True


def _remove_directory(directory: str) -> bool:
    try:
        Path(directory).rmdir()
    except OSError as exc:
        logger.warning("Could not remove %s (%s)", directory, exc)
        return False
    return True


def _strip_file(
    path: str,
    options: StripOptions | None,
    *,
    backup_suffix: str | None,
    dry_run: bool,
) -> bool:
    """Strip one Python file, returning whether it changed."""
    source_path = Path(path)
    try:
        original = source_path.read_text(encoding="utf-8")
        stripped = strip_source(original, options)
    except (OSError, UnicodeDecodeError) as exc:
        logger.warning("Skipping unreadable file %s (%s)", path, exc)
        return False
    except SOURCE_ERRORS as exc:
        logger.warning("Skipping invalid Python file %s (%s)", path, exc)
        return False
    if stripped == original:
        return False

    logger.info("%s %s", "Would strip" if dry_run else "Stripping", path)
    if dry_run:
        return True
    if backup_suffix:
        backup_path = source_path.with_name(f"{source_path.name}{backup_suffix}")
        write_text_atomic(backup_path, original)
    write_text_atomic(source_path, stripped)
    return True
