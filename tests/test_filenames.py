from __future__ import annotations

from pathlib import Path

import pytest

from crawler import UniqueNames
from crawler import safe_filename
from crawler import slugify
from crawler import split_extension


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("report.pdf", ("report", ".pdf")),
        ("backup.tar.gz", ("backup", ".tar.gz")),
        (".env", (".env", "")),
        ("README", ("README", "")),
        ("v1.2 final", ("v1.2 final", "")),
    ],
)
def test_split_extension(name: str, expected: tuple[str, str]) -> None:
    assert split_extension(name) == expected


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("a:b?.pdf", "a_b_.pdf"),
        ("CON.txt", "CON_.txt"),
        ("notes. ", "notes"),
        ("  two   spaces .txt", "two spaces .txt"),
        ("", "_"),
    ],
)
def test_safe_filename_repairs_names(name: str, expected: str) -> None:
    assert safe_filename(name) == expected


def test_safe_filename_shortens_the_stem_and_keeps_the_extension() -> None:
    result = safe_filename("x" * 300 + ".docx", max_length=50)

    assert len(result) == 50
    assert result.endswith(".docx")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Invoice Acme March 2024", "invoice-acme-march-2024"),
        ("İstanbul Şirket Raporu", "istanbul-sirket-raporu"),
        ("Çal\u0131şma_Ğüö", "calisma-guo"),
        ("Straße Øl", "strasse-ol"),
        ("Отчёт 2024", "отчет-2024"),
        ("--", ""),
    ],
)
def test_slugify(text: str, expected: str) -> None:
    assert slugify(text) == expected


def test_slugify_takes_a_separator() -> None:
    assert slugify("Q1 Report", separator="_") == "q1_report"


def test_unique_names_numbers_clashes_ignoring_case(tmp_path: Path) -> None:
    (tmp_path / "mail.pst").write_text("old", encoding="utf-8")
    (tmp_path / "mail-01.pst").write_text("old", encoding="utf-8")
    names = UniqueNames(tmp_path.as_posix())

    assert names.reserve("box.ost") == "box.ost"
    assert names.reserve("Mail.pst") == "Mail-02.pst"
    assert names.reserve("mail.PST") == "mail-03.PST"
    assert names.reserve("box.ost") == "box-01.ost"
    assert names.reserve("backup.tar.gz") == "backup.tar.gz"
    assert names.reserve("backup.tar.gz") == "backup-01.tar.gz"


def test_unique_names_accepts_a_missing_directory(tmp_path: Path) -> None:
    names = UniqueNames((tmp_path / "missing").as_posix())

    assert names.reserve("a.txt") == "a.txt"
    assert names.reserve("a.txt") == "a-01.txt"


def test_safe_filename_of_only_dots_and_spaces() -> None:
    assert safe_filename(". .") == "_"


def test_unique_names_give_up_after_9999(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("crawler._filenames._MAX_UNIQUE_NUMBER", 2)
    names = UniqueNames(tmp_path.as_posix())
    for _ in range(3):
        names.reserve("mail.pst")  # mail.pst, mail-01.pst, mail-02.pst

    with pytest.raises(FileExistsError, match="No free name left"):
        names.reserve("mail.pst")
