"""Finds the slowest queries by combining two sources.

pg_stat_statements knows how often each query ran and its average time. Our `runs` table
knows the original text and which queries hit the time limit. The fingerprint (Postgres's
query id) connects the two: it is equal for queries that differ only in their values.
"""

from dataclasses import dataclass

import psycopg

from samerows.app_database import open_app_database
from samerows.connections import connect_as_admin
from samerows.settings import DatabaseSettings

# Keeps SELECT queries sent by our reader role. EXPLAIN and other commands are left out.
STATISTICS_SQL = r"""
SELECT queryid, calls, mean_exec_time, query
FROM pg_stat_statements
WHERE dbid = (SELECT oid FROM pg_database WHERE datname = current_database())
  AND userid = %s::regrole
  AND query ~* '^(\s|--[^\n]*\n)*(select|with|\()'
"""

# The most recent run of every saved query.
LATEST_RUNS_SQL = """
SELECT DISTINCT ON (q.id) q.id, q.name, q.sql_text, q.fingerprint, r.status, r.duration_ms
FROM queries q
JOIN runs r ON r.query_id = q.id
WHERE q.database_name = %s
ORDER BY q.id, r.id DESC
"""


@dataclass(frozen=True)
class QueryStatistics:
    fingerprint: int
    calls: int
    average_ms: float
    text_without_values: str


@dataclass(frozen=True)
class LatestRun:
    query_id: int
    name: str
    sql_text: str
    fingerprint: int
    status: str
    duration_ms: float


@dataclass(frozen=True)
class SlowQuery:
    fingerprint: int
    calls: int
    time_ms: float  # average, or the time limit if it was stopped
    timed_out: bool
    query_id: int | None  # None: we never saw the original text, so it cannot be optimized
    name: str
    sql_text: str


def find_slow_queries(settings: DatabaseSettings, database_name: str, count: int) -> list[SlowQuery]:
    with connect_as_admin(settings, database_name) as connection:
        statistics = read_statistics(connection, settings.reader_user)
    with open_app_database(settings) as connection:
        latest_runs = read_latest_runs(connection, database_name)
    return rank_slow_queries(statistics, latest_runs)[:count]


def read_statistics(connection: psycopg.Connection, reader_user: str) -> list[QueryStatistics]:
    rows = connection.execute(STATISTICS_SQL, [reader_user]).fetchall()
    return [QueryStatistics(*row) for row in rows]


def read_latest_runs(connection: psycopg.Connection, database_name: str) -> list[LatestRun]:
    return [LatestRun(*row) for row in connection.execute(LATEST_RUNS_SQL, [database_name])]


def rank_slow_queries(statistics: list[QueryStatistics], latest_runs: list[LatestRun]) -> list[SlowQuery]:
    """One entry per fingerprint, slowest first."""
    statistics_by_fingerprint = {entry.fingerprint: entry for entry in statistics}
    # Several saved queries can share a fingerprint. The slowest one is the best example.
    slowest_run: dict[int, LatestRun] = {}
    for run in sorted(latest_runs, key=lambda run: run.duration_ms):
        slowest_run[run.fingerprint] = run

    slow_queries = [
        combine(fingerprint, statistics_by_fingerprint.get(fingerprint), slowest_run.get(fingerprint))
        for fingerprint in statistics_by_fingerprint.keys() | slowest_run.keys()
    ]
    # Runs that ended in an error say nothing about speed.
    useful = [query for query in slow_queries if query is not None]
    return sorted(useful, key=lambda query: (-query.time_ms, query.fingerprint))


def combine(
    fingerprint: int, statistics: QueryStatistics | None, run: LatestRun | None
) -> SlowQuery | None:
    timed_out = run is not None and run.status == "timeout"
    if statistics is None and not timed_out:
        return None

    calls = statistics.calls if statistics else 0
    time_ms = statistics.average_ms if statistics else 0.0
    if run is None:
        assert statistics is not None
        text = statistics.text_without_values
        return SlowQuery(fingerprint, calls, time_ms, False, None, "(original text unknown)", text)
    if timed_out:
        time_ms = max(time_ms, run.duration_ms)
    return SlowQuery(fingerprint, calls, time_ms, timed_out, run.query_id, run.name, run.sql_text)
