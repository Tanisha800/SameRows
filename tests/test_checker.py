"""Tests for the label rules. Above all: a problem must never become NO_DIFFERENCE_FOUND."""

import pytest

from samerows.check import checker
from samerows.check.checker import check_queries
from samerows.check.models import CheckSettings, Label

FEW_DATABASES = CheckSettings(database_count=20)


def check(old_sql: str, new_sql: str, schema_sql: str, settings: CheckSettings = FEW_DATABASES):
    return check_queries(old_sql, new_sql, schema_sql, settings)


@pytest.mark.parametrize(
    ("query", "expected_reason"),
    [
        ("DELETE FROM orders", "only a SELECT"),
        ("SELECT id FROM orders LIMIT 1", "LIMIT"),
        ("SELECT random() FROM orders", "changes between runs"),
        ("SELECT id FROM missing_table", "not a table"),
        ("SELECT missing_column FROM orders", "does not exist"),
        # the same result everywhere, so agreement shows nothing
        ("SELECT id FROM orders WHERE 1 = 2", "nothing was tested"),
        # only some databases contain a zero quantity difference, so only some fail
        ("SELECT 1 / (id - 1) AS x FROM customers", "division by zero"),
    ],
)
def test_query_that_cannot_be_checked(query: str, expected_reason: str, schema_sql: str) -> None:
    result = check(query, query, schema_sql)
    assert result.label is Label.CANNOT_CHECK
    assert expected_reason in result.reason


def test_query_timeout(schema_sql: str) -> None:
    joins = " CROSS JOIN ".join(f"customers c{number}" for number in range(14))
    query = f"SELECT COUNT(*) AS n FROM {joins}"
    settings = CheckSettings(database_count=12, statement_timeout_ms=100)
    result = check(query, query, schema_sql, settings)
    assert result.label is Label.CANNOT_CHECK
    assert "out of time" in result.reason


def test_too_many_result_rows(schema_sql: str) -> None:
    query = "SELECT a.id FROM customers a CROSS JOIN customers b"
    result = check(query, query, schema_sql, CheckSettings(database_count=20, max_result_rows=10))
    assert result.label is Label.CANNOT_CHECK
    assert "more than 10 rows" in result.reason


def test_total_time_budget(schema_sql: str) -> None:
    query = "SELECT id FROM orders"
    result = check(query, query, schema_sql, CheckSettings(time_budget_seconds=0))
    assert result.label is Label.CANNOT_CHECK


def test_unexpected_crash(schema_sql: str, monkeypatch: pytest.MonkeyPatch) -> None:
    def crash(*arguments: object) -> None:
        raise RuntimeError("bug in the checker")

    monkeypatch.setattr(checker, "compare_queries", crash)
    result = check("SELECT id FROM orders", "SELECT id FROM orders", schema_sql)
    assert result.label is Label.CANNOT_CHECK
    assert "bug in the checker" in result.reason


def test_renamed_column_is_rejected(schema_sql: str) -> None:
    result = check("SELECT id FROM orders", "SELECT id AS order_id FROM orders", schema_sql)
    assert result.label is Label.REJECTED


def test_missing_order_by_is_rejected(schema_sql: str) -> None:
    old_sql = "SELECT id FROM orders ORDER BY total, id"
    result = check(old_sql, "SELECT id FROM orders", schema_sql)
    assert result.label is Label.REJECTED
    assert "wrong order" in result.reason


def test_large_limit_is_not_approved_by_tiny_databases(schema_sql: str) -> None:
    # Generated tables have at most 5 rows, so LIMIT 100 never removes anything.
    old_sql = "SELECT id FROM orders ORDER BY id LIMIT 100"
    result = check(old_sql, "SELECT id FROM orders ORDER BY id", schema_sql)
    assert result.label is Label.CANNOT_CHECK


def test_failing_example_is_small_and_repeatable(schema_sql: str) -> None:
    old_sql = "SELECT DISTINCT city FROM customers"
    new_sql = "SELECT city FROM customers"
    first = check(old_sql, new_sql, schema_sql)
    second = check(old_sql, new_sql, schema_sql)

    assert first == second
    assert first.failing_example is not None
    assert len(first.failing_example.database["customers"]) == 2  # two equal cities are enough
