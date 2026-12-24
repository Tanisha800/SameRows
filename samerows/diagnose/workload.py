"""Runs a folder of queries and records how long each one took.

Two things make our own records necessary, besides pg_stat_statements:
- it replaces values with $1, and we need the real ones to check and time a query later
- it does not record queries that were stopped by the time limit, which are the slowest ones
"""

import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import psycopg
from sqlglot.tokens import Tokenizer, TokenType

from samerows.app_database import Run, RunConditions, open_app_database, save_plan, save_query, save_run
from samerows.connections import connect_as_admin, connect_as_reader
from samerows.diagnose.plans import get_fingerprint, get_plan, get_total_cost
from samerows.settings import DatabaseSettings

# Settings that change how fast a query runs.
TIMING_SETTINGS = [
    "server_version",
    "shared_buffers",
    "work_mem",
    "effective_cache_size",
    "random_page_cost",
    "max_parallel_workers_per_gather",
    "jit",
]

ROWS_PER_FETCH = 1_000


@dataclass(frozen=True)
class WorkloadQuery:
    name: str
    sql_text: str


def load_workload(folder: Path) -> list[WorkloadQuery]:
    queries = []
    for file in sorted(folder.glob("*.sql")):
        statements = split_statements(file.read_text())
        for number, statement in enumerate(statements, start=1):
            name = file.stem if len(statements) == 1 else f"{file.stem}_part{number}"
            queries.append(WorkloadQuery(name, statement))
    return queries


def split_statements(sql_text: str) -> list[str]:
    """Split on semicolons, but not on those inside text values or comments."""
    statements = []
    start = 0
    tokens = Tokenizer(dialect="postgres").tokenize(sql_text)
    for token in tokens:
        if token.token_type is TokenType.SEMICOLON:
            statements.append(sql_text[start : token.start].strip())
            start = token.end + 1
    if tokens and tokens[-1].end >= start:
        statements.append(sql_text[start:].strip())
    return [statement for statement in statements if statement]


def run_workload(
    settings: DatabaseSettings,
    database_name: str,
    queries: list[WorkloadQuery],
    timeout_ms: int,
    max_rows: int,
    on_finished: Callable[[WorkloadQuery, Run], None],
) -> None:
    """Run the queries one by one, because parallel runs would slow each other down."""
    conditions = read_run_conditions(settings, database_name, timeout_ms)
    with (
        open_app_database(settings) as app_database,
        connect_as_reader(settings, database_name, timeout_ms) as reader,
    ):
        for query in queries:
            try:
                plan = get_plan(reader, query.sql_text)
            except psycopg.Error as error:
                # Without a plan there is no fingerprint to save it under, so just report it.
                on_finished(query, Run("error", 0.0, None, first_line(error)))
                continue

            query_id = save_query(
                app_database, database_name, query.name, query.sql_text, get_fingerprint(plan)
            )
            save_plan(app_database, query_id, plan, get_total_cost(plan))
            run = run_and_time(reader, query.sql_text, max_rows)
            save_run(app_database, query_id, run, conditions)
            app_database.commit()  # keep finished runs if the workload is interrupted
            on_finished(query, run)


def run_and_time(reader: psycopg.Connection, query_sql: str, max_rows: int) -> Run:
    row_count = 0
    status, error_message = "finished", None
    started = time.perf_counter()
    try:
        # stream() reads a few rows at a time, so a large result does not fill our memory.
        rows = reader.cursor().stream(query_sql, size=ROWS_PER_FETCH)
        for _ in rows:
            row_count += 1
            if row_count > max_rows:
                status = "too_many_rows"
                rows.close()  # also cancels the query in Postgres
                break
    except psycopg.errors.QueryCanceled:
        status = "timeout"
    except psycopg.Error as error:
        status, error_message = "error", first_line(error)
    duration_ms = (time.perf_counter() - started) * 1_000
    reader.rollback()
    return Run(status, duration_ms, row_count if status == "finished" else None, error_message)


def read_run_conditions(settings: DatabaseSettings, database_name: str, timeout_ms: int) -> RunConditions:
    with connect_as_admin(settings, database_name) as admin:
        size_row = admin.execute("SELECT pg_database_size(current_database())").fetchone()
        assert size_row is not None
        setting_rows = admin.execute(
            "SELECT name, current_setting(name) FROM pg_settings WHERE name = ANY(%s)", [TIMING_SETTINGS]
        ).fetchall()
    return RunConditions(timeout_ms, size_row[0], dict(setting_rows))


def first_line(error: psycopg.Error) -> str:
    return str(error).splitlines()[0] if str(error) else type(error).__name__
