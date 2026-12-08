from __future__ import annotations

import logging
from pathlib import Path

import pytest

from crawler import Crawler
from crawler._pipeline import Step
from crawler._pipeline import StepSettings
from crawler._pipeline import run_steps

# The chain behind `crawler find ... --move-to DIR --compress A.zip`, called
# directly. Each step gets the paths the step before it produced.


def test_unknown_step_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Unknown step 'shred'"):
        run_steps(Crawler(tmp_path), [], [Step("shred")], StepSettings())


def test_rename_case_rejects_an_unknown_case(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="case must be one of"):
        run_steps(
            Crawler(tmp_path), [], [Step("rename-case", ("shout",))], StepSettings()
        )


def test_compress_with_nothing_to_compress_writes_nothing(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    archive = tmp_path / "empty.zip"

    with caplog.at_level(logging.WARNING):
        result = run_steps(
            Crawler(tmp_path), [], [Step("compress", (str(archive),))], StepSettings()
        )

    assert result == []
    assert not archive.exists()
    assert "Nothing to compress" in caplog.text


def test_compress_dry_run_names_the_archive_without_writing_it(
    sample_tree: Path, tmp_path: Path
) -> None:
    archive = tmp_path / "docs.zip"
    paths = [(sample_tree / "a.txt").as_posix()]

    result = run_steps(
        Crawler(sample_tree),
        paths,
        [Step("compress", (str(archive),))],
        StepSettings(dry_run=True),
    )

    assert result == [archive.as_posix()]
    assert not archive.exists()
