"""These tests skip our own validation on purpose: the database must be safe by itself."""

from collections.abc import Iterator

import psycopg
import pytest

from samerows.check.sandbox import QueryFailed, Sandbox
from samerows.settings import load_database_settings


@pytest.fixture(scope="module")
def sandbox(schema_sql: str) -> Iterator[Sandbox]:
    with Sandbox(load_database_settings(), schema_sql, statement_timeout_ms=200, max_result_rows=100) as open_sandbox:
        yield open_sandbox


@pytest.mark.parametrize(
    "query",
    [
        "DELETE FROM orders",
        "CREATE TABLE extra (id int)",
        "CREATE TEMP TABLE extra (id int)",
        "WITH d AS (DELETE FROM orders RETURNING *) SELECT * FROM d",
        "SELECT 1; SELECT 2",
        "SELECT pg_read_file('/etc/passwd')",
        "COPY (SELECT 1) TO PROGRAM 'true'",
    ],
)
def test_reader_cannot_do_harm(sandbox: Sandbox, query: str) -> None:
    with pytest.raises(QueryFailed):
        sandbox.run_query(query)


@pytest.mark.parametrize(
    "statement", ["DELETE FROM orders", "CREATE TABLE extra (id int)", "SELECT pg_read_file('/etc/passwd')"]
)
def test_role_itself_is_harmless(sandbox: Sandbox, statement: str) -> None:
    # run_query only accepts a SELECT, so go around it. Read-only mode is switched off too:
    # the role must have no permission even then.
    reader = sandbox._reader
    reader.read_only = False
    try:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            reader.execute(statement)
    finally:
        reader.rollback()
        reader.read_only = True


def test_reader_is_not_a_superuser(sandbox: Sandbox) -> None:
    query = "SELECT rolsuper FROM pg_roles WHERE rolname = current_user"
    assert sandbox.run_query(query).rows == [(False,)]


def test_slow_query_is_stopped(sandbox: Sandbox) -> None:
    with pytest.raises(QueryFailed, match="out of time"):
        sandbox.run_query("SELECT pg_sleep(5)")
    assert sandbox.run_query("SELECT 1").rows == [(1,)]  # the connection still works


def test_large_result_is_refused_not_cut_short(sandbox: Sandbox) -> None:
    assert len(sandbox.run_query("SELECT generate_series(1, 100)").rows) == 100
    with pytest.raises(QueryFailed, match="more than 100 rows"):
        sandbox.run_query("SELECT generate_series(1, 101)")


def test_scratch_database_is_dropped(schema_sql: str) -> None:
    settings = load_database_settings()
    with Sandbox(settings, schema_sql, statement_timeout_ms=200, max_result_rows=100) as open_sandbox:
        name = open_sandbox.run_query("SELECT current_database()").rows[0][0]
    with psycopg.connect(
        host=settings.host,
        port=settings.port,
        dbname="samerows",
        user=settings.admin_user,
        password=settings.admin_password,
    ) as connection:
        found = connection.execute("SELECT 1 FROM pg_database WHERE datname = %s", [name]).fetchone()
    assert found is None
