"""Chained command line steps, where the paths of one step feed the next.

Steps come from shell pipes (`crawler find ... | crawler remove`) or from chain
options in one command (`crawler find ... --compress a.zip --move-to archive`).
"""

from __future__ import annotations

import argparse
import logging
import os
import posixpath
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TextIO
from typing import cast

from crawler._compression import compress
from crawler._core import Crawler
from crawler._naming import NAME_CASE_CHOICES
from crawler._naming import NameCase
from crawler._scanning import normalize_path

__all__ = [
    "AppendStep",
    "Step",
    "StepSettings",
    "read_input_paths",
    "run_steps",
]

logger = logging.getLogger(__name__)

_LAST_STEPS = frozenset({"remove"})


@dataclass(frozen=True)
class Step:
    """One step of a chain: its name, such as `"move"`, and its arguments."""

    name: str
    values: tuple[str, ...] = ()


@dataclass(frozen=True)
class StepSettings:
    """Options that apply to every step of a chain.

    `root` is the `--root` the user gave, or `None` when it was left out.
    `unique_names` makes `move` and `copy` number clashing names instead of
    skipping them.
    """

    overwrite: bool = False
    unique_names: bool = False
    dry_run: bool = False
    regex: bool = False
    root: str | None = None


class AppendStep(argparse.Action):
    """Record a chain option as a `Step`, keeping the order of the command line."""

    def __call__(
        self,
        parser: argparse.ArgumentParser,
        namespace: argparse.Namespace,
        values: str | Sequence[str] | None,
        option_string: str | None = None,
    ) -> None:
        if values is None:
            arguments: tuple[str, ...] = ()
        elif isinstance(values, str):
            arguments = (values,)
        else:
            arguments = tuple(values)
        steps = list(getattr(namespace, self.dest, None) or ())
        steps.append(Step(self.const, arguments))
        setattr(namespace, self.dest, steps)


def read_input_paths(
    arguments: Sequence[str], stream: TextIO | None = None
) -> list[str] | None:
    """Return the paths given as arguments, or else the lines piped into stdin.

    Return `None` when there are no arguments and stdin is a terminal, so the
    caller can apply its own default.
    """
    if arguments:
        return list(arguments)
    source = stream if stream is not None else sys.stdin
    if source is None or source.isatty():
        return None

    paths: list[str] = []
    for line in source:
        path = line.strip()
        if path:
            paths.append(path)
    return paths


def run_steps(
    crawler: Crawler,
    paths: Sequence[str],
    steps: Sequence[Step],
    settings: StepSettings,
) -> list[str]:
    """Run `steps` in order, each on the paths the previous one produced.

    Return the paths of the last step. Raise `ValueError` when a step that
    leaves nothing to pass on, such as `remove`, is not the last one.
    """
    for step in steps[:-1]:
        if step.name in _LAST_STEPS:
            raise ValueError(f"{step.name} must be the last step of a chain")

    current = list(paths)
    for step in steps:
        current = _run_step(crawler, current, step, settings)
    return current


def _run_step(
    crawler: Crawler, paths: list[str], step: Step, settings: StepSettings
) -> list[str]:
    if step.name == "remove":
        return crawler.remove(paths, dry_run=settings.dry_run)
    if step.name == "move":
        return crawler.move(
            paths,
            step.values[0],
            overwrite=settings.overwrite,
            unique_names=settings.unique_names,
            dry_run=settings.dry_run,
        )
    if step.name == "copy":
        return crawler.copy(
            paths,
            step.values[0],
            overwrite=settings.overwrite,
            unique_names=settings.unique_names,
            dry_run=settings.dry_run,
        )
    if step.name == "rename":
        pattern, replacement = step.values
        renamed = crawler.batch_rename(
            paths, pattern, replacement, regex=settings.regex, dry_run=settings.dry_run
        )
        return _apply_renames(paths, renamed)
    if step.name == "rename-case":
        case = _name_case(step.values[0])
        renamed = crawler.rename_case(paths, case, dry_run=settings.dry_run)
        return _apply_renames(paths, renamed)
    if step.name == "compress":
        return _compress(crawler, paths, step.values[0], settings)
    raise ValueError(f"Unknown step {step.name!r}")


def _name_case(value: str) -> NameCase:
    if value not in NAME_CASE_CHOICES:
        raise ValueError(f"case must be one of {NAME_CASE_CHOICES}, got {value!r}")
    return cast("NameCase", value)


def _apply_renames(paths: list[str], renamed: list[tuple[str, str]]) -> list[str]:
    """Return `paths` with renamed files replaced by their new names."""
    new_names = dict(renamed)
    result: list[str] = []
    for path in paths:
        normalized = normalize_path(path)
        result.append(new_names.get(normalized, normalized))
    return result


def _compress(
    crawler: Crawler, paths: list[str], archive: str, settings: StepSettings
) -> list[str]:
    if not paths:
        logger.warning("Nothing to compress into %s", archive)
        return []

    base = settings.root if settings.root is not None else _common_parent(paths)
    if settings.dry_run:
        logger.info("Would compress %d path(s) into %s", len(paths), archive)
        return [normalize_path(archive)]
    created = compress(
        paths,
        archive,
        root=base,
        overwrite=settings.overwrite,
        show_progress=crawler.show_progress,
    )
    return [created]


def _common_parent(paths: list[str]) -> str:
    """Return the deepest directory that contains every path in `paths`."""
    parents = [posixpath.dirname(normalize_path(path)) for path in paths]
    try:
        return os.path.commonpath(parents)
    except ValueError as exc:
        raise ValueError("Paths share no common directory; pass --root") from exc
