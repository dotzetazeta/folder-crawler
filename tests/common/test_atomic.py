from __future__ import annotations

from pathlib import Path

import pytest

from crawler._common.atomic import atomic_path
from crawler._common.atomic import write_text_atomic


def test_write_text_atomic_replaces_the_target(tmp_path: Path) -> None:
    target = tmp_path / "out.txt"
    target.write_text("old", encoding="utf-8")

    write_text_atomic(target, "new")

    assert target.read_text(encoding="utf-8") == "new"
    assert [path.name for path in tmp_path.iterdir()] == ["out.txt"]


def test_atomic_path_leaves_target_untouched_when_interrupted(tmp_path: Path) -> None:
    target = tmp_path / "out.txt"
    target.write_text("old", encoding="utf-8")

    with pytest.raises(KeyboardInterrupt), atomic_path(target) as temporary:
        temporary.write_text("partial", encoding="utf-8")
        raise KeyboardInterrupt

    assert target.read_text(encoding="utf-8") == "old"
    assert [path.name for path in tmp_path.iterdir()] == ["out.txt"]
