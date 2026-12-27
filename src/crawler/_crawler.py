"""The `Crawler` class: find files below one or more folders and work on them."""

from __future__ import annotations

import logging
import posixpath
from collections.abc import Callable
from collections.abc import Iterable
from collections.abc import Iterator
from collections.abc import Mapping
from collections.abc import Sequence
from datetime import date
from datetime import datetime
from pathlib import Path

from crawler._common.atomic import write_text_atomic
from crawler._common.categories import categorize
from crawler._common.categories import normalize_extensions
from crawler._common.changes import IfExists
from crawler._common.changes import Outcome
from crawler._common.defaults import DEFAULT_BUNDLE_EXTRA_FILES
from crawler._common.defaults import DEFAULT_CACHE_DIR_PATTERNS
from crawler._common.defaults import DEFAULT_CACHE_FILE_PATTERNS
from crawler._common.inputs import PathInput
from crawler._common.inputs import name_list
from crawler._common.inputs import path_list
from crawler._common.names import NameCase
from crawler._common.names import convert_case
from crawler._common.names import split_extension
from crawler._common.paths import is_real_directory
from crawler._common.paths import normalize_path
from crawler._common.progress import ProgressMeter
from crawler._compare.comparison import Comparison
from crawler._compare.comparison import compare_files
from crawler._compare.duplicates import DuplicateBy
from crawler._compare.duplicates import DuplicateGroup
from crawler._compare.duplicates import Keep
from crawler._compare.duplicates import find_duplicate_groups
from crawler._compare.duplicates import group_by_content
from crawler._exceptions import IncompleteError
from crawler._find.file_info import FileInfo
from crawler._find.file_info import read_file_info
from crawler._find.in_archives import ArchivedFile
from crawler._find.in_archives import search_archives
from crawler._find.properties import read_dates_taken
from crawler._find.search import Criteria
from crawler._find.search import search
from crawler._move.patterns import NamePattern
from crawler._move.transfer import Action
from crawler._move.transfer import Transfer
from crawler._pack.bundle import join_files
from crawler._pack.bundle import split_bundle
from crawler._pack.compression import IfArchiveExists
from crawler._pack.compression import add_member
from crawler._pack.compression import pack
from crawler._python.strip import StripSettings
from crawler._python.strip import strip_files
from crawler._remove.caches import find_cache_items
from crawler._remove.empty_directories import remove_empty_directories
from crawler._remove.paths import remove_paths
from crawler._report.summary import Summary
from crawler._report.summary import summarize
from crawler._report.tree import TreeRenderer
from crawler._scan.protection import ProtectedPaths
from crawler._scan.sorting import SortBy
from crawler._scan.sorting import SortOrder
from crawler._scan.sorting import sort_paths
from crawler._scan.sorting import validate_sort_options
from crawler._scan.walk import ScanOptions
from crawler._scan.walk import walk_paths

__all__ = ["Crawler"]

logger = logging.getLogger(__name__)

_PAST_TENSES: dict[Action, str] = {
    "move": "moved",
    "copy": "copied",
    "rename": "renamed",
}


class Crawler:
    """Find files below one or more folders and work on them.

    Without a folder, the current one is used. Hidden files are included. Folders named
    in `ignore_dirs` are not entered, nor any subfolder with `recursive=False`. Lists of
    files are sorted by `sort_by`: `"name"`, `"type"`, `"date"` or `"size"`.

    The folders are read once, at the first call that needs their files. The methods of
    this object keep the list in step with what they change; call `scan` after other
    programs changed something.

    Methods that change files take `dry_run=True`, which does the same checks and
    changes nothing. When some files fail, the others are still processed, and
    `IncompleteError` then tells what was `done` and what `failed`.
    """

    def __init__(
        self,
        *roots: PathInput,
        recursive: bool = True,
        ignore_dirs: str | Iterable[str] = (),
        follow_symlinks: bool = False,
        sort_by: SortBy = "name",
        sort_order: SortOrder = "asc",
        show_progress: bool = False,
    ) -> None:
        validate_sort_options(sort_by, sort_order)
        self.roots = _checked_roots(roots)
        self.sort_by: SortBy = sort_by
        self.sort_order: SortOrder = sort_order
        self.show_progress = show_progress
        self._options = ScanOptions(
            recursive=recursive,
            ignore_dirs=name_list(ignore_dirs),
            follow_symlinks=follow_symlinks,
        )
        self._files: list[str] | None = None
        # Old to new path of the last move or rename, which `undo` takes back.
        self.last_change: dict[str, str] = {}

    def __repr__(self) -> str:
        roots = ", ".join(repr(root) for root in self.roots)
        return f"Crawler({roots})"

    def scan(self) -> list[str]:
        """Read the folders again and return every file in them."""
        found: dict[str, None] = {}
        with self._meter("Scanning") as meter:
            for path in meter.track(self.iter_paths()):
                found[path] = None
        self._files = self._sort(found)
        return list(self._files)

    def iter_paths(self, *, include_dirs: bool = False) -> Iterator[str]:
        """Yield the paths one at a time, unsorted, for folders of any size."""
        for root in self.roots:
            yield from walk_paths(root, self._options, include_dirs=include_dirs)

    def find(
        self,
        pattern: str | None = None,
        *,
        name: str | None = None,
        extensions: str | Iterable[str] | None = None,
        category: str | Iterable[str] | None = None,
        regex: str | None = None,
        ignore_case: bool = False,
        min_size: int | str | None = None,
        max_size: int | str | None = None,
        modified_after: date | str | None = None,
        modified_before: date | str | None = None,
        contains: str | None = None,
        properties: Mapping[str, object] | None = None,
        write_to: PathInput | None = None,
    ) -> list[str]:
        """Return the files that match every criterion, or all files without any.

        - `pattern`: a file name pattern such as `"*.pdf"`. With a `/` it is compared
          with the end of the path: `"old/temp/*"` finds the files right in such a
          folder, and `"old/temp/**"` those in its subfolders too.
        - `name`: a part of the file name.
        - `extensions`: such as `["pdf", ".md", "tar.gz"]`.
        - `category`: such as `"images"` or `["images", "video"]`.
        - `regex`: a regular expression, searched in the whole path written with `/`.
        - `min_size`, `max_size`: bytes, or text such as `"10 MB"`.
        - `modified_after`, `modified_before`: a `date`, a `datetime` or
          `"YYYY-MM-DD"`. The day itself is included.
        - `contains`: text in the file. Binary files such as PDF are not searched.
        - `properties`: patterns for file properties, such as `{"Author": "*Acme*"}`.
          This needs ExifTool in PATH.

        `pattern` and `regex` tell upper from lower case unless `ignore_case` is true;
        the others never do. `write_to` also writes the paths to a file, one per line.
        """
        criteria = Criteria(
            pattern=pattern,
            name=name,
            extensions=extensions,
            category=category,
            regex=regex,
            ignore_case=ignore_case,
            min_size=min_size,
            max_size=max_size,
            modified_after=modified_after,
            modified_before=modified_before,
            contains=contains,
            properties=properties,
        )
        found = search(self._scanned(), criteria, show_progress=self.show_progress)
        if write_to is not None:
            _write_lines(write_to, found)
        return found

    def find_in_archives(
        self,
        pattern: str | None = None,
        *,
        name: str | None = None,
        extensions: str | Iterable[str] | None = None,
        category: str | Iterable[str] | None = None,
        regex: str | None = None,
        ignore_case: bool = False,
        min_size: int | str | None = None,
        max_size: int | str | None = None,
        modified_after: date | str | None = None,
        modified_before: date | str | None = None,
    ) -> list[ArchivedFile]:
        """Return the files inside `.zip`, `.tar.gz`, `.gz` and `.7z` files that match.

        The criteria are those of `find`. Nothing is unpacked; `extract` with
        `members=[found.name]` gets a file out. Raise `IncompleteError` when an archive
        cannot be read; a `.7z` file needs the extra `7z`.
        """
        criteria = Criteria(
            pattern=pattern,
            name=name,
            extensions=extensions,
            category=category,
            regex=regex,
            ignore_case=ignore_case,
            min_size=min_size,
            max_size=max_size,
            modified_after=modified_after,
            modified_before=modified_before,
        )
        archives = self.find(extensions=["zip", "tar.gz", "tgz", "gz", "7z"])
        failed: dict[str, str] = {}
        found = search_archives(
            archives, criteria, failed, show_progress=self.show_progress
        )
        _raise_failures("searched", found, failed)
        return found

    def file_info(
        self,
        files: Iterable[PathInput] | None = None,
        *,
        properties: str | Iterable[str] = (),
    ) -> list[FileInfo]:
        """Return path, size, date and category of `files`, or of all files.

        `properties` adds file properties such as `["Author", "PageCount"]`, read with
        ExifTool.
        """
        paths = self._scanned() if files is None else path_list(files)
        names = name_list(properties)
        return read_file_info(paths, names, show_progress=self.show_progress)

    def group_by_category(self) -> dict[str, list[str]]:
        """Return the files grouped by category, such as `images`."""
        groups: dict[str, list[str]] = {}
        for path in self._scanned():
            groups.setdefault(categorize(path), []).append(path)
        return groups

    def stats(self) -> Summary:
        """Return the number of files and their size, by category and by extension."""
        return summarize(self.roots, self._scanned(), show_progress=self.show_progress)

    def tree(
        self,
        *,
        max_depth: int | None = None,
        show_hidden: bool = True,
        show_size: bool = False,
        write_to: PathInput | None = None,
    ) -> str:
        """Return the folders and files as a drawing of lines.

        `write_to` also writes it to a Markdown file.
        """
        lines: list[str] = []
        for root in self.roots:
            renderer = TreeRenderer(
                root=root,
                options=self._options,
                max_depth=max_depth if self._options.recursive else 1,
                show_hidden=show_hidden,
                show_size=show_size,
                sort_by=self.sort_by,
                sort_order=self.sort_order,
            )
            lines.extend(renderer.render())
        drawing = "\n".join(lines)
        if write_to is not None:
            title = ", ".join(f"`{root}`" for root in self.roots)
            text = f"# Directory tree of {title}\n\n```\n{drawing}\n```\n"
            write_text_atomic(_output_path(write_to), text)
        return drawing

    def compare(self, other: PathInput) -> Comparison:
        """Compare the files with those of the folder `other`, by place and content.

        The settings of this object, such as `ignore_dirs`, count for both sides.
        """
        [other_root] = _checked_roots([other])
        others: dict[str, str] = {}
        for path in walk_paths(other_root, self._options):
            others[posixpath.relpath(path, other_root)] = path
        files = {self._relative(path): path for path in self._scanned()}
        return compare_files(files, others, show_progress=self.show_progress)

    def find_duplicates(self, by: DuplicateBy = "content") -> list[DuplicateGroup]:
        """Return the groups of files with the same content, or the same `"name"`.

        Links to a file and empty files are no duplicates.
        """
        return find_duplicate_groups(
            self._scanned(), by, show_progress=self.show_progress
        )

    def find_copies_of(self, folder: PathInput) -> list[str]:
        """Return the files whose content is also somewhere in `folder`.

        Names and places do not matter, and files in `folder` itself are not returned.
        Empty files and links are no copies.
        """
        [root] = _checked_roots([folder])
        originals = dict.fromkeys(walk_paths(root, self._options))
        others = [path for path in self._scanned() if path not in originals]
        # A hard link to an original is not a copy. The search takes the first name of
        # a file, so the originals come first.
        groups = group_by_content(
            [*originals, *others], show_progress=self.show_progress
        )
        copies: list[str] = []
        for group in groups:
            own = [path for path in group.files if path not in originals]
            if len(own) < len(group.files):
                copies.extend(own)
        return self._sort(copies)

    def remove_duplicates(
        self, *, keep: Keep = "oldest", to_trash: bool = False, dry_run: bool = False
    ) -> list[str]:
        """Delete all files but one of each group with the same content.

        `keep` is `"oldest"`, `"newest"`, or the `"first"` or `"last"` in the order of
        `sort_by`. Files in version control data and Python environments are never
        deleted, nor another file because of them. Return the deleted paths.
        """
        protected = ProtectedPaths()
        removable: list[str] = []
        for group in self.find_duplicates():
            files = [path for path in group.files if not protected.contains_file(path)]
            if len(files) > 1:
                remaining = DuplicateGroup(group.key, group.size, files)
                removable.extend(remaining.extras(keep))
        return self.remove(removable, to_trash=to_trash, dry_run=dry_run)

    def move(
        self,
        files: Iterable[PathInput],
        destination: PathInput,
        *,
        subfolder: str = "",
        if_exists: IfExists = "error",
        dry_run: bool = False,
    ) -> dict[str, str]:
        """Move files into the folder `destination`; return old and new paths.

        `subfolder` sorts them: `"{category}"`, `"{modified:%Y/%m}"`, `"{taken:%Y}"`,
        `"{extension}"` or `"{folder}"`, which is their folder below the root.
        `{taken}` is the date of a photo or video and needs ExifTool; files without one
        go to `undated`. Missing folders are created.

        When a name is taken, `FileExistsError` is raised before anything is moved.
        `if_exists="skip"` leaves such files where they are, `"overwrite"` replaces the
        existing files, and `"rename"` numbers the new name: `mail-01.pst`.
        """
        pairs = self._plan(files, destination, subfolder)
        return self._transfer("move", pairs, if_exists, dry_run)

    def copy(
        self,
        files: Iterable[PathInput],
        destination: PathInput,
        *,
        subfolder: str = "",
        if_exists: IfExists = "error",
        dry_run: bool = False,
    ) -> dict[str, str]:
        """Copy files into the folder `destination`; return old and new paths.

        `subfolder` and `if_exists` work as in `move`. The copies keep their dates, and
        folders are copied with their contents.
        """
        pairs = self._plan(files, destination, subfolder)
        return self._transfer("copy", pairs, if_exists, dry_run)

    def rename(
        self,
        files: Iterable[PathInput],
        name: str | Callable[[str], str],
        *,
        if_exists: IfExists = "error",
        dry_run: bool = False,
    ) -> dict[str, str]:
        """Rename files; return old and new paths.

        `name` is a pattern such as `"{modified:%Y-%m-%d} {name}{extension}"` or
        `"scan-{number:03}{extension}"`, where the number counts `files` in their order,
        or a function that gets the old file name and returns the new one. `if_exists`
        works as in `move`.
        """
        paths = path_list(files)
        if callable(name):
            names = [name(posixpath.basename(path)) for path in paths]
        else:
            filled = self._fill(NamePattern(name), paths)
            # A file that is gone keeps its name here and fails when it is renamed.
            names = [
                text if text is not None else _name_of(path)
                for path, text in zip(paths, filled, strict=True)
            ]
            _check_extensions(paths, names, name)
        pairs: list[tuple[str, str]] = []
        for path, new_name in zip(paths, names, strict=True):
            directory, old_name = posixpath.split(path)
            if new_name in ("", ".", "..") or "/" in new_name or "\\" in new_name:
                raise ValueError(f"Cannot rename {old_name!r} to {new_name!r}")
            pairs.append((path, posixpath.join(directory, new_name)))
        return self._transfer("rename", pairs, if_exists, dry_run)

    def rename_case(
        self,
        files: Iterable[PathInput],
        case: NameCase,
        *,
        if_exists: IfExists = "error",
        dry_run: bool = False,
    ) -> dict[str, str]:
        """Rename files to `"snake"`, `"camel"` or `"pascal"` case.

        The extension stays: `myReport.PDF` becomes `my_report.PDF`.
        """

        def new_name(name: str) -> str:
            stem, extension = split_extension(name)
            return f"{convert_case(stem, case)}{extension}"

        return self.rename(files, new_name, if_exists=if_exists, dry_run=dry_run)

    def undo(self, *, dry_run: bool = False) -> dict[str, str]:
        """Take back the last move or rename of this object; return old and new paths.

        A file that was replaced with `if_exists="overwrite"` does not come back. A file
        whose old place is taken stays and is reported in `IncompleteError`.
        """
        pairs = [(target, source) for source, target in self.last_change.items()]
        pairs.reverse()
        outcome = Outcome()
        transfer = Transfer(
            "move", dry_run=dry_run, show_progress=self.show_progress, is_undo=True
        )
        try:
            transfer.run(pairs, outcome)
        finally:
            if not dry_run:
                self._update_files(outcome, is_gone=True)
                for source in outcome.done.values():
                    self.last_change.pop(source, None)
        _raise_failures("moved back", outcome.done, outcome.failed)
        return outcome.done

    def remove(
        self,
        files: Iterable[PathInput],
        *,
        to_trash: bool = False,
        dry_run: bool = False,
    ) -> list[str]:
        """Delete files and folders for good, or move them to the recycle bin.

        `to_trash=True` uses the recycle bin of the system. A disk without one, such as
        a network drive on Windows, may delete the files at once. Raise `ValueError` for
        a folder of this object. Return the deleted paths.
        """
        paths = path_list(files)
        for path in paths:
            self._refuse_root(path)
        outcome = Outcome()
        try:
            remove_paths(
                paths,
                outcome,
                to_trash=to_trash,
                dry_run=dry_run,
                show_progress=self.show_progress,
            )
        finally:
            if not dry_run:
                self._forget(outcome)
        _raise_failures("removed", list(outcome.done), outcome.failed)
        return list(outcome.done)

    def clean_cache(
        self,
        *,
        dir_patterns: str | Iterable[str] = DEFAULT_CACHE_DIR_PATTERNS,
        file_patterns: str | Iterable[str] = DEFAULT_CACHE_FILE_PATTERNS,
        dry_run: bool = False,
    ) -> list[str]:
        """Delete caches such as `__pycache__` and `Thumbs.db`; return their paths.

        Version control data and Python environments are never entered, so virtual
        environments keep working.
        """
        found: list[str] = []
        for root in self.roots:
            items = find_cache_items(
                root,
                name_list(dir_patterns),
                name_list(file_patterns),
                self._options,
                show_progress=self.show_progress,
            )
            found.extend(items.directories + items.files)
        return self.remove(found, dry_run=dry_run)

    def remove_empty_dirs(self, *, dry_run: bool = False) -> list[str]:
        """Delete empty folders, also those that only held empty ones.

        Version control data and Python environments are left alone. Return the paths.
        """
        removed: list[str] = []
        failed: dict[str, str] = {}
        for root in self.roots:
            removed.extend(
                remove_empty_directories(root, self._options, failed, dry_run=dry_run)
            )
        _raise_failures("removed", removed, failed)
        return removed

    def compress(
        self,
        files: Iterable[PathInput],
        archive: PathInput,
        *,
        if_exists: IfArchiveExists = "error",
        remove_originals: bool = False,
        dry_run: bool = False,
    ) -> str:
        """Pack files into a `.zip`, `.tar.gz` or `.gz` file and return its path.

        They keep their folders below the root of this object. With several roots, the
        name of the root comes first. An existing archive raises `FileExistsError`;
        `if_exists` can be `"overwrite"` or `"rename"`.

        `remove_originals=True` deletes the files after the archive was read back and
        compared with them.
        """
        paths = path_list(files)
        members: dict[str, str] = {}
        for path in self._with_contents(paths, exclude=normalize_path(archive)):
            add_member(members, path, self._relative(path))
        try:
            return pack(
                [(path, name) for name, path in members.items()],
                archive,
                if_exists=if_exists,
                remove_originals=remove_originals,
                dry_run=dry_run,
                show_progress=self.show_progress,
            )
        finally:
            if not dry_run:
                self._recheck([*members.values(), normalize_path(archive)])

    def strip(
        self,
        files: Iterable[PathInput] | None = None,
        *,
        comments: bool = True,
        docstrings: bool = True,
        sort_imports: bool = True,
        format: bool = True,
        backup_suffix: str | None = ".bak",
        dry_run: bool = False,
    ) -> list[str]:
        """Strip comments and docstrings from Python files; return the changed ones.

        Without `files`, every `.py` file is processed, except in version control data
        and Python environments. `comments=False` and `docstrings=False` keep them.
        Afterward imports are sorted with isort and the code is formatted with Black,
        which need `pip install folder-crawler[python]`; `sort_imports=False` and
        `format=False` turn that off. A copy of each changed file is kept with
        `backup_suffix`, unless that is `None`.
        """
        if files is None:
            paths = search(self._unprotected(), Criteria(extensions="py"))
        else:
            paths = path_list(files)
        settings = StripSettings(
            comments, docstrings, sort_imports, format, backup_suffix, dry_run
        )
        failed: dict[str, str] = {}
        changed = strip_files(paths, settings, failed, show_progress=self.show_progress)
        _raise_failures("stripped", changed, failed)
        return changed

    def join(
        self,
        output_file: PathInput,
        *,
        extensions: str | Iterable[str] | None = None,
        extra_files: str | Iterable[str] = DEFAULT_BUNDLE_EXTRA_FILES,
        ignore_dirs: str | Iterable[str] = (),
    ) -> str:
        """Write the text files into one file, from which `split` rebuilds them.

        Without `extensions`, every text file is taken; with them, also the files named
        in `extra_files`, such as `pyproject.toml`. Binary files, folders named in
        `ignore_dirs`, version control data and Python environments are left out. Return
        the path of `output_file`.
        """
        wanted = normalize_extensions(extensions)
        extra_names = frozenset(name_list(extra_files))
        ignored = frozenset(name_list(ignore_dirs))
        members: list[tuple[str, str]] = []
        for path in self._unprotected():
            relative = self._relative(path)
            folder, name = posixpath.split(relative)
            if ignored.intersection(folder.split("/")):
                continue
            extension = posixpath.splitext(name)[1].lower()
            if wanted is None or extension in wanted or name in extra_names:
                members.append((path, relative))
        members.sort()
        join_files(members, output_file, show_progress=self.show_progress)
        return normalize_path(output_file)

    @staticmethod
    def split(
        bundle_file: PathInput, destination: PathInput, *, if_exists: IfExists = "error"
    ) -> list[str]:
        """Rebuild the files of a bundle made by `join`; return their paths."""
        return split_bundle(bundle_file, destination, if_exists=if_exists)

    def _meter(self, description: str) -> ProgressMeter:
        return ProgressMeter(description, enabled=self.show_progress)

    def _scanned(self) -> list[str]:
        """Return the files in sorted order, reading the folders the first time."""
        if self._files is None:
            self.scan()
        return self._files or []

    def _unprotected(self) -> list[str]:
        protected = ProtectedPaths()
        return [path for path in self._scanned() if not protected.contains_file(path)]

    def _sort(self, paths: Iterable[str]) -> list[str]:
        return sort_paths(paths, self.sort_by, self.sort_order)

    def _root_of(self, path: str) -> str | None:
        """Return the root that `path` is below, the outermost one of several."""
        for root in sorted(self.roots, key=len):
            if path.startswith(f"{root.rstrip('/')}/"):
                return root
        return None

    def _relative(self, path: str) -> str:
        """Return `path` below its root, starting with the root's name if several."""
        root = self._root_of(path)
        if root is None:
            raise ValueError(
                f"{path} is not below {self!r}; for files from anywhere use the "
                "function crawler.compress, or another Crawler"
            )
        relative = posixpath.relpath(path, root)
        if len(self.roots) == 1:
            return relative
        return posixpath.join(posixpath.basename(root), relative)

    def _refuse_root(self, path: str) -> None:
        for root in self.roots:
            if Path(root).is_relative_to(path):
                raise ValueError(f"Refusing {path}, it holds the root {root}")

    def _plan(
        self, files: Iterable[PathInput], destination: PathInput, subfolder: str
    ) -> list[tuple[str, str]]:
        """Return each file with the path it goes to."""
        paths = path_list(files)
        directory = Path(destination).expanduser().resolve().as_posix()
        folders: list[str | None] = [None] * len(paths)
        if subfolder:
            pattern = NamePattern(subfolder.replace("\\", "/"))
            folders = self._fill(pattern, paths)
        pairs: list[tuple[str, str]] = []
        for path, folder in zip(paths, folders, strict=True):
            parts = [part for part in (folder or "").split("/") if part]
            if ".." in parts:
                raise ValueError(f"subfolder must stay in the destination: {folder!r}")
            pairs.append((path, posixpath.join(directory, *parts, _name_of(path))))
        return pairs

    def _fill(self, pattern: NamePattern, paths: Sequence[str]) -> list[str | None]:
        """Return the text of `pattern` for each path, or `None` for a missing file."""
        dates: dict[str, datetime] = {}
        if "taken" in pattern.fields:
            dates = read_dates_taken(paths, show_progress=self.show_progress)
        texts: list[str | None] = []
        for number, path in enumerate(paths, start=1):
            if not Path(path).exists():
                texts.append(None)
                continue
            folder = ""
            if "folder" in pattern.fields:
                folder = posixpath.dirname(self._relative(path))
            texts.append(
                pattern.fill(path, folder=folder, number=number, taken=dates.get(path))
            )
        return texts

    def _transfer(
        self,
        action: Action,
        pairs: Sequence[tuple[str, str]],
        if_exists: IfExists,
        dry_run: bool,
    ) -> dict[str, str]:
        """Move, copy or rename, and keep the list of files right if interrupted."""
        transfer = Transfer(
            action,
            if_exists=if_exists,
            dry_run=dry_run,
            show_progress=self.show_progress,
        )
        if action != "copy":
            for source, _ in pairs:
                self._refuse_root(source)
        outcome = Outcome()
        try:
            transfer.run(pairs, outcome)
        finally:
            if not dry_run:
                self._update_files(outcome, is_gone=action != "copy")
                if action != "copy" and outcome.done:
                    self.last_change = dict(outcome.done)
        _raise_failures(_PAST_TENSES[action], outcome.done, outcome.failed)
        return outcome.done

    def _update_files(self, outcome: Outcome, *, is_gone: bool) -> None:
        if is_gone:
            self._forget(outcome)
        self._remember(outcome.done.values())

    def _forget(self, outcome: Outcome) -> None:
        """Drop the paths that went away, and everything below their directories."""
        if self._files is None:
            return
        prefixes = tuple(f"{path}/" for path in outcome.directories)
        kept: list[str] = []
        for path in self._files:
            if path not in outcome.done and not path.startswith(prefixes):
                kept.append(path)
        self._files = kept

    def _remember(self, added: Iterable[str]) -> None:
        """Add files that landed below a root, in sorted order."""
        if self._files is None:
            return
        known = dict.fromkeys(self._files)
        for path in added:
            if self._root_of(path) is None:
                continue
            if not is_real_directory(path):
                known[path] = None
                continue
            for file_path in walk_paths(path, self._options):
                known[file_path] = None
        self._files = self._sort(known)

    def _recheck(self, paths: Iterable[str]) -> None:
        """Bring the list in step with the disk for paths that may be gone or new."""
        if self._files is None:
            return
        outcome = Outcome()
        present: list[str] = []
        for path in paths:
            if Path(path).is_file():
                present.append(path)
            else:
                outcome.done[path] = path
        self._forget(outcome)
        self._remember(present)

    def _with_contents(self, paths: Iterable[str], *, exclude: str) -> Iterator[str]:
        """Yield the paths and what is in the directories among them."""
        for path in paths:
            if path == exclude:
                continue
            if not Path(path).exists():
                raise FileNotFoundError(f"No such file or directory: {path}")
            if path not in self.roots:
                yield path
            if not Path(path).is_dir():
                continue
            for inner in walk_paths(path, self._options, include_dirs=True):
                if inner != exclude:
                    yield inner


def _checked_roots(roots: Iterable[PathInput]) -> list[str]:
    """Return the roots as full paths, raising `OSError` when one is no directory."""
    checked: dict[str, None] = {}
    for root in list(roots) or ["."]:
        path = Path(normalize_path(root)).resolve()
        if not path.exists():
            raise FileNotFoundError(f"Folder does not exist: {path.as_posix()}")
        if not path.is_dir():
            raise NotADirectoryError(f"Not a folder: {path.as_posix()}")
        checked[path.as_posix()] = None
    return list(checked)


def _check_extensions(paths: Sequence[str], names: Sequence[str], text: str) -> None:
    """Raise `ValueError` when a pattern would take the extension from a file."""
    for path, name in zip(paths, names, strict=True):
        extension = split_extension(_name_of(path))[1]
        if extension and not split_extension(name)[1]:
            raise ValueError(
                f"{text!r} would drop the extension of {_name_of(path)!r}; "
                "end it with {extension}"
            )


def _name_of(path: str) -> str:
    return posixpath.basename(path)


def _output_path(path: PathInput) -> Path:
    return Path(normalize_path(path))


def _write_lines(output_file: PathInput, lines: Iterable[str]) -> None:
    path = _output_path(output_file)
    write_text_atomic(path, "".join(f"{line}\n" for line in lines))
    logger.info("Wrote the results to %s", path.as_posix())


def _raise_failures(action: str, done: object, failed: dict[str, str]) -> None:
    if failed:
        raise IncompleteError(action, done, failed)
