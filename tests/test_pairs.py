"""The most important tests: planted mistakes must be caught, correct rewrites must not be rejected."""

from pathlib import Path

import pytest

from samerows.check.checker import check_queries
from samerows.check.models import Label

PAIRS_FOLDER = Path(__file__).resolve().parent.parent / "benchmarks" / "pairs"


def list_pairs(kind: str) -> list[Path]:
    return sorted(old_file.parent for old_file in (PAIRS_FOLDER / kind).glob("*/old.sql"))


def read_pair(folder: Path) -> tuple[str, str]:
    return (folder / "old.sql").read_text(), (folder / "new.sql").read_text()


def test_all_twenty_pairs_are_present() -> None:
    assert len(list_pairs("planted")) == 10
    assert len(list_pairs("equivalent")) == 10


@pytest.mark.parametrize("folder", list_pairs("planted"), ids=lambda folder: folder.name)
def test_planted_mistake_is_rejected(folder: Path, schema_sql: str) -> None:
    old_sql, new_sql = read_pair(folder)

    result = check_queries(old_sql, new_sql, schema_sql)

    assert result.label is Label.REJECTED, result.reason
    assert result.failing_example is not None
    assert result.failing_example.old_rows != result.failing_example.new_rows


@pytest.mark.parametrize("folder", list_pairs("equivalent"), ids=lambda folder: folder.name)
def test_equivalent_rewrite_is_not_rejected(folder: Path, schema_sql: str) -> None:
    old_sql, new_sql = read_pair(folder)

    result = check_queries(old_sql, new_sql, schema_sql)

    assert result.label is Label.NO_DIFFERENCE_FOUND, result.reason
