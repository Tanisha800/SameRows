"""Types shared by the checker modules."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Any

# One table row: column name -> value. Values are whatever Python type psycopg returns.
Row = dict[str, Any]

# A whole test database: table name -> rows.
Database = dict[str, list[Row]]


class Label(StrEnum):
    REJECTED = "REJECTED"
    NO_DIFFERENCE_FOUND = "NO_DIFFERENCE_FOUND"
    CANNOT_CHECK = "CANNOT_CHECK"


class CannotCheck(Exception):
    """The checker cannot give a trustworthy answer. The message says why."""


@dataclass(frozen=True)
class CheckSettings:
    seed: int = 1
    database_count: int = 200
    max_rows_per_table: int = 5
    statement_timeout_ms: int = 2_000
    max_result_rows: int = 10_000
    time_budget_seconds: float = 60.0


@dataclass(frozen=True)
class QueryResult:
    column_names: tuple[str, ...]
    column_types: tuple[int, ...]  # Postgres type ids
    rows: list[tuple[Any, ...]]


@dataclass(frozen=True)
class FailingExample:
    database: Database
    old_columns: tuple[str, ...]
    old_rows: list[tuple[Any, ...]]
    new_columns: tuple[str, ...]
    new_rows: list[tuple[Any, ...]]
    seed: int
    database_number: int


@dataclass(frozen=True)
class CheckResult:
    label: Label
    reason: str
    databases_tested: int = 0
    failing_example: FailingExample | None = None
