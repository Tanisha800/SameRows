"""Tests for finding slow queries. They use a small temporary database, not DSB."""

import uuid
from collections.abc import Iterator

import psycopg
import pytest
from psycopg import sql

from samerows.app_database import Run, open_app_database
from samerows.connections import connect_as_admin, connect_as_reader
from samerows.diagnose.plans import find_expensive_steps, get_plan
from samerows.diagnose.slow_queries import LatestRun, QueryStatistics, find_slow_queries, rank_slow_queries
from samerows.diagnose.workload import WorkloadQuery, run_and_time, run_workload, split_statements
from samerows.settings import DatabaseSettings, load_database_settings


@pytest.fixture(scope="module")
def settings() -> DatabaseSettings:
    return load_database_settings()


@pytest.fixture(scope="module")
def small_database(settings: DatabaseSettings) -> Iterator[str]:
    name = f"samerows_scratch_{uuid.uuid4().hex[:12]}"
    with connect_as_admin(settings, "samerows", autocommit=True) as server:
        server.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            with connect_as_admin(settings, name) as admin:
                admin.execute("CREATE EXTENSION pg_stat_statements")
                admin.execute("CREATE TABLE numbers AS SELECT generate_series(1, 1000) AS n")
                admin.execute(
                    sql.SQL("GRANT SELECT ON numbers TO {}").format(sql.Identifier(settings.reader_user))
                )
            yield name
        finally:
            server.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))
            with open_app_database(settings) as app_database:
                app_database.execute("DELETE FROM queries WHERE database_name = %s", [name])


def test_split_statements() -> None:
    text = "SELECT ';' AS a; -- first; query\nSELECT 2;\n\n"
    assert split_statements(text) == ["SELECT ';' AS a", "-- first; query\nSELECT 2"]
    assert split_statements("SELECT 1") == ["SELECT 1"]
    assert split_statements("  \n") == []


def test_plan_steps_are_sorted_by_their_own_cost() -> None:
    scan = {"Node Type": "Seq Scan", "Relation Name": "orders", "Total Cost": 90.0, "Plan Rows": 5}
    plan = {"Plan": {"Node Type": "Sort", "Total Cost": 100.0, "Plan Rows": 5, "Plans": [scan]}}
    steps = find_expensive_steps(plan, 2)
    assert [(step.description, step.own_cost) for step in steps] == [("Seq Scan on orders", 90.0), ("Sort", 10.0)]


def test_plan_refuses_a_second_statement(settings: DatabaseSettings, small_database: str) -> None:
    with connect_as_reader(settings, small_database, 1_000) as reader:
        with pytest.raises(psycopg.errors.SyntaxError):
            get_plan(reader, "SELECT 1; SELECT 2")


def test_run_outcomes(settings: DatabaseSettings, small_database: str) -> None:
    with connect_as_reader(settings, small_database, 200) as reader:
        assert run_and_time(reader, "SELECT n FROM numbers", 1_000).row_count == 1_000
        assert run_and_time(reader, "SELECT n FROM numbers", 999).status == "too_many_rows"
        assert run_and_time(reader, "SELECT pg_sleep(5)", 10).status == "timeout"
        assert run_and_time(reader, "SELECT 1 / 0", 10).status == "error"
        # the connection still works after every kind of failure
        assert run_and_time(reader, "SELECT 1", 10).status == "finished"


def test_slow_queries_are_found(settings: DatabaseSettings, small_database: str) -> None:
    queries = [
        WorkloadQuery("fast", "SELECT n FROM numbers WHERE n = 5"),
        WorkloadQuery("same_but_other_value", "SELECT n FROM numbers WHERE n = 6"),
        WorkloadQuery("slow", "SELECT COUNT(*), pg_sleep(0.1) FROM numbers WHERE n > 7"),
        WorkloadQuery("stopped", "SELECT pg_sleep(5) FROM numbers"),
        WorkloadQuery("broken", "SELECT missing FROM numbers"),
    ]
    outcomes: dict[str, str] = {}

    def remember(query: WorkloadQuery, run: Run) -> None:
        outcomes[query.name] = run.status

    run_workload(settings, small_database, queries, timeout_ms=400, max_rows=10_000, on_finished=remember)
    found = find_slow_queries(settings, small_database, count=10)

    assert outcomes["stopped"] == "timeout"
    assert outcomes["broken"] == "error"
    assert [query.name for query in found[:2]] == ["stopped", "slow"]
    assert found[0].timed_out and found[0].time_ms >= 400
    assert found[1].sql_text.endswith("n > 7")  # the real value, not $1

    # the two fast queries differ only in a value, so they are one entry with two calls
    fast = [query for query in found if query.name in ("fast", "same_but_other_value")]
    assert len(fast) == 1
    assert fast[0].calls == 2


def test_query_seen_only_by_postgres_is_still_listed() -> None:
    statistics = [QueryStatistics(1, 3, 50.0, "SELECT n FROM numbers WHERE n = $1")]
    failed_run = LatestRun(9, "failed", "SELECT 1/0", 2, "error", 999.0)
    [only_query] = rank_slow_queries(statistics, [failed_run])
    assert only_query.query_id is None
    assert only_query.time_ms == 50.0
