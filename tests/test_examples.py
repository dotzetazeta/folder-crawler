from __future__ import annotations

import runpy
import sys
from pathlib import Path

import pytest

from conftest import names_in
from conftest import write_files

SCRIPT = Path(__file__).parent.parent / "examples" / "move_mailboxes.py"


def test_move_mailboxes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write_files(tmp_path, {"a/mail.pst": "1", "b/Mail.PST": "2", "all/mail.pst": "0"})
    arguments = [str(SCRIPT), str(tmp_path), str(tmp_path / "all")]
    monkeypatch.setattr(sys, "argv", arguments)

    with pytest.raises(SystemExit) as caught:
        runpy.run_path(str(SCRIPT), run_name="__main__")

    assert caught.value.code == 0
    assert names_in(tmp_path) == ["all/Mail-02.PST", "all/mail-01.pst", "all/mail.pst"]
