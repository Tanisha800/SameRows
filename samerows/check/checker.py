"""Runs all steps and picks exactly one label.

Safety rule: NO_DIFFERENCE_FOUND is returned in one place only, after every planned database
was tested without an error. Every other way out is REJECTED or CANNOT_CHECK.
"""

import logging
import random
import time
from dataclasses import dataclass, field

import psycopg
from sqlglot import exp

from samerows.check.data_generator import choose_shape, collect_constants, fill_database
from samerows.check.determinism import check_is_deterministic
from samerows.check.models import (
    CannotCheck,
    CheckResult,
    CheckSettings,
    Database,
    FailingExample,
    Label,
    QueryResult,
)
from samerows.check.query_validation import parse_query
from samerows.check.result_comparison import (
    OrderProbe,
    build_order_probe,
    find_difference,
    find_tie_group_sizes,
)
from samerows.check.sandbox import QueryFailed, Sandbox
from samerows.check.schema_reader import Table, find_used_tables, read_schema, tables_in_insert_order
from samerows.settings import load_database_settings
from samerows.check.shrinker import shrink_database

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class QueryPair:
    old_sql: str
    new_sql: str
    order_probe: OrderProbe | None


@dataclass(frozen=True)
class Comparison:
    old: QueryResult
    new: QueryResult
    difference: str | None


@dataclass
class Evidence:
    """What the test databases actually exercised."""

    databases_tested: int = 0
    different_old_results: set[str] = field(default_factory=set)
    filled_tables: set[str] = field(default_factory=set)
    first_error: str | None = None


def check_queries(
    old_sql: str, new_sql: str, schema_sql: str, settings: CheckSettings = CheckSettings()
) -> CheckResult:
    """Look for a database on which the two queries return different results."""
    try:
        return run_check(old_sql, new_sql, schema_sql, settings)
    except CannotCheck as error:
        return CheckResult(Label.CANNOT_CHECK, str(error))
    except Exception as error:
        # Any unexpected failure must end as CANNOT_CHECK, never as a pass.
        logger.exception("The checker failed")
        return CheckResult(Label.CANNOT_CHECK, f"checker error: {type(error).__name__}: {error}")


def run_check(old_sql: str, new_sql: str, schema_sql: str, settings: CheckSettings) -> CheckResult:
    deadline = time.monotonic() + settings.time_budget_seconds
    old_query = parse_with_name("old", old_sql)
    new_query = parse_with_name("new", new_sql)
    pair = QueryPair(old_sql, new_sql, build_order_probe(old_query))

    with Sandbox(
        load_database_settings(), schema_sql, settings.statement_timeout_ms, settings.max_result_rows
    ) as sandbox:
        schema = read_schema(sandbox.admin)
        check_is_deterministic(old_query, schema)
        check_is_deterministic(new_query, schema)
        check_limits_are_testable([old_query, new_query], settings.max_rows_per_table)
        used_tables = find_used_tables([old_query, new_query], schema)
        tables = tables_in_insert_order(used_tables, schema)
        constants = collect_constants([old_query, new_query], schema)

        evidence = Evidence()
        for number in range(settings.database_count):
            if time.monotonic() > deadline:
                raise CannotCheck(f"out of time after {number} of {settings.database_count} databases")

            # Each database has its own seed, so number 57 can be rebuilt without the first 56.
            rng = random.Random(f"{settings.seed}:{number}")
            shape = choose_shape(number, tables, settings.max_rows_per_table, rng)
            sandbox.clear_tables(tables)
            database = fill_database(tables, shape, constants, rng, sandbox.try_insert)
            sandbox.commit()

            try:
                comparison = compare_queries(sandbox, pair)
            except QueryFailed as error:
                evidence.first_error = evidence.first_error or str(error)
                if error.will_always_fail:
                    break
                continue  # another database may still show a real difference

            evidence.databases_tested += 1
            if comparison.difference is not None:
                example = build_failing_example(
                    sandbox, pair, tables, database, settings.seed, number, deadline
                )
                return CheckResult(
                    Label.REJECTED, comparison.difference, evidence.databases_tested, example
                )
            record_evidence(evidence, comparison.old, database)

    check_evidence(evidence, used_tables)
    return CheckResult(
        Label.NO_DIFFERENCE_FOUND,
        f"same results on {evidence.databases_tested} generated databases",
        evidence.databases_tested,
    )


def parse_with_name(name: str, query_sql: str) -> exp.Query:
    try:
        return parse_query(query_sql)
    except CannotCheck as error:
        raise CannotCheck(f"{name} query: {error}") from error


def check_limits_are_testable(queries: list[exp.Query], max_rows: int) -> None:
    """Refuse a LIMIT our tiny tables cannot reach: removing LIMIT 100 would go unnoticed."""
    for query in queries:
        for clause in query.find_all(exp.Limit, exp.Fetch, exp.Offset):
            amount = clause.args.get("count") if isinstance(clause, exp.Fetch) else clause.expression
            is_small_number = (
                isinstance(amount, exp.Literal) and amount.this.isdigit() and int(amount.this) < max_rows
            )
            if not is_small_number:
                raise CannotCheck(
                    f"{clause.sql('postgres').strip()} is too large to test: "
                    f"generated tables have at most {max_rows} rows"
                )


def compare_queries(sandbox: Sandbox, pair: QueryPair) -> Comparison:
    old_result = run_named_query(sandbox, "old", pair.old_sql)
    new_result = run_named_query(sandbox, "new", pair.new_sql)
    tie_group_sizes = None
    if pair.order_probe is not None:
        probe_result = run_named_query(sandbox, "sort-key", pair.order_probe.sql)
        tie_group_sizes = find_tie_group_sizes(old_result, pair.order_probe, probe_result)
    return Comparison(old_result, new_result, find_difference(old_result, new_result, tie_group_sizes))


def run_named_query(sandbox: Sandbox, name: str, query_sql: str) -> QueryResult:
    try:
        return sandbox.run_query(query_sql)
    except QueryFailed as error:
        raise QueryFailed(f"the {name} query failed: {error}", error.will_always_fail) from error


def record_evidence(evidence: Evidence, old_result: QueryResult, database: Database) -> None:
    evidence.different_old_results.add(repr(sorted(map(repr, old_result.rows))))
    evidence.filled_tables.update(name for name, rows in database.items() if rows)


def check_evidence(evidence: Evidence, used_tables: set[str]) -> None:
    """Raise CannotCheck if agreement between the queries would mean little or nothing."""
    if evidence.first_error is not None:
        raise CannotCheck(evidence.first_error)
    never_filled = used_tables - evidence.filled_tables
    if never_filled:
        raise CannotCheck(f"no valid rows could be generated for: {', '.join(sorted(never_filled))}")
    if len(evidence.different_old_results) < 2:
        raise CannotCheck("the old query gave the same result on every database, so nothing was tested")


def build_failing_example(
    sandbox: Sandbox,
    pair: QueryPair,
    tables: list[Table],
    database: Database,
    seed: int,
    database_number: int,
    deadline: float,
) -> FailingExample:
    def still_differs(candidate: Database) -> bool:
        if time.monotonic() > deadline:
            return False  # out of time: keep the example we have
        try:
            sandbox.load_exactly(tables, candidate)
            return compare_queries(sandbox, pair).difference is not None
        except (psycopg.IntegrityError, QueryFailed):
            return False  # not a valid database, or no longer a clean difference

    smallest_found = shrink_database(database, still_differs)
    sandbox.load_exactly(tables, smallest_found)
    comparison = compare_queries(sandbox, pair)
    return FailingExample(
        database=smallest_found,
        old_columns=comparison.old.column_names,
        old_rows=comparison.old.rows,
        new_columns=comparison.new.column_names,
        new_rows=comparison.new.rows,
        seed=seed,
        database_number=database_number,
    )
