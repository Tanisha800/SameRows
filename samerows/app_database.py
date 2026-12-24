"""Stores what SameRows learns: queries, plans and runs."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from samerows.connections import connect_as_admin
from samerows.settings import DatabaseSettings

APP_DATABASE = "samerows"
APP_SCHEMA_FILE = Path(__file__).resolve().parent.parent / "db" / "app_schema.sql"


@dataclass(frozen=True)
class Run:
    status: str  # finished, timeout, too_many_rows or error
    duration_ms: float
    row_count: int | None
    error_message: str | None


@dataclass(frozen=True)
class RunConditions:
    """What a timing depends on besides the query. Saved so a run can be repeated."""

    timeout_ms: int
    database_size_bytes: int
    postgres_settings: dict[str, str]


def open_app_database(settings: DatabaseSettings) -> psycopg.Connection:
    connection = connect_as_admin(settings, APP_DATABASE)
    connection.execute("SET client_min_messages = warning")  # hide "table already exists" notices
    connection.execute(APP_SCHEMA_FILE.read_text())
    connection.commit()
    return connection


def save_query(
    connection: psycopg.Connection, database_name: str, name: str, sql_text: str, fingerprint: int
) -> int:
    """Return the query's id. Saving the same query twice gives the same id."""
    row = connection.execute(
        """
        INSERT INTO queries (database_name, name, sql_text, fingerprint)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (database_name, name, sql_hash) DO UPDATE SET fingerprint = EXCLUDED.fingerprint
        RETURNING id
        """,
        [database_name, name, sql_text, fingerprint],
    ).fetchone()
    assert row is not None
    return row[0]


def save_plan(connection: psycopg.Connection, query_id: int, plan: dict[str, Any], cost: float) -> None:
    connection.execute(
        "INSERT INTO plans (query_id, plan, estimated_cost) VALUES (%s, %s, %s)",
        [query_id, Jsonb(plan), cost],
    )


def save_run(connection: psycopg.Connection, query_id: int, run: Run, conditions: RunConditions) -> None:
    connection.execute(
        """
        INSERT INTO runs (query_id, status, duration_ms, row_count, error_message,
                          timeout_ms, database_size_bytes, postgres_settings)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """,
        [
            query_id,
            run.status,
            run.duration_ms,
            run.row_count,
            run.error_message,
            conditions.timeout_ms,
            conditions.database_size_bytes,
            Jsonb(conditions.postgres_settings),
        ],
    )
