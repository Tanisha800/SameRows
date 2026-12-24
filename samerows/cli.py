"""Command line.

    samerows check old.sql new.sql     look for a difference between two queries
    samerows workload folder/          run queries on the sandbox copy and record their times
    samerows diagnose                  list the slowest queries and where their plans are costly

Exit codes of check: 0 no difference found, 1 rejected, 2 wrong usage, 3 cannot check.
"""

import argparse
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from samerows.app_database import Run
from samerows.check.checker import check_queries
from samerows.check.models import CheckResult, CheckSettings, FailingExample, Label
from samerows.connections import connect_as_reader
from samerows.diagnose.plans import find_expensive_steps, get_plan
from samerows.diagnose.slow_queries import find_slow_queries
from samerows.diagnose.workload import WorkloadQuery, load_workload, run_workload
from samerows.settings import load_database_settings

EXIT_CODES = {Label.NO_DIFFERENCE_FOUND: 0, Label.REJECTED: 1, Label.CANNOT_CHECK: 3}
DEFAULT_SCHEMA = Path(__file__).resolve().parent.parent / "db" / "sample_schema.sql"
DEFAULT_DATABASE = "dsb"
MAX_WORKLOAD_ROWS = 1_000_000
PLAN_TIMEOUT_MS = 30_000


def main(arguments: list[str] | None = None) -> int:
    parser = build_parser()
    options = parser.parse_args(arguments)
    if options.command == "check":
        return run_check_command(parser, options)
    if options.command == "workload":
        return run_workload_command(parser, options)
    return run_diagnose_command(options)


def run_check_command(parser: argparse.ArgumentParser, options: argparse.Namespace) -> int:
    try:
        old_sql = options.old.read_text()
        new_sql = options.new.read_text()
        schema_sql = options.schema.read_text()
    except (OSError, UnicodeDecodeError) as error:
        parser.error(str(error))  # exits with code 2

    settings = CheckSettings(seed=options.seed, database_count=options.databases)
    result = check_queries(old_sql, new_sql, schema_sql, settings)
    print(format_result(result))
    return EXIT_CODES[result.label]


def run_workload_command(parser: argparse.ArgumentParser, options: argparse.Namespace) -> int:
    queries = [query for query in load_workload(options.folder) if options.only in query.name]
    if not queries:
        parser.error(f"no matching .sql files in {options.folder}")

    statuses: Counter[str] = Counter()

    def report(query: WorkloadQuery, run: Run) -> None:
        statuses[run.status] += 1
        details = run.error_message or (f"{run.row_count} rows" if run.row_count is not None else "")
        print(f"{query.name:<40} {run.duration_ms:>10,.0f} ms  {run.status:<14} {details}", flush=True)

    run_workload(
        load_database_settings(),
        options.database,
        queries,
        timeout_ms=options.timeout_seconds * 1_000,
        max_rows=MAX_WORKLOAD_ROWS,
        on_finished=report,
    )
    print("\nTotal: " + ", ".join(f"{count} {status}" for status, count in statuses.most_common()))
    return 1 if statuses["error"] else 0


def run_diagnose_command(options: argparse.Namespace) -> int:
    settings = load_database_settings()
    slow_queries = find_slow_queries(settings, options.database, options.top)
    if not slow_queries:
        print("No queries recorded yet. Run: samerows workload FOLDER")
        return 0

    with connect_as_reader(settings, options.database, PLAN_TIMEOUT_MS) as reader:
        for position, query in enumerate(slow_queries, start=1):
            time_text = f"stopped after {query.time_ms:,.0f}" if query.timed_out else f"{query.time_ms:,.0f}"
            print(f"{position}. {query.name}: {time_text} ms, {query.calls} finished runs")
            if query.query_id is None:
                continue  # without the real values there is nothing to plan
            for step in find_expensive_steps(get_plan(reader, query.sql_text), count=3):
                print(f"     {step.description:<40} cost {step.own_cost:>14,.0f}  about {step.estimated_rows:,} rows")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="samerows", description="Faster Postgres queries. Same rows.")
    commands = parser.add_subparsers(dest="command", required=True)

    check = commands.add_parser("check", help="look for a database where two queries differ")
    check.add_argument("old", type=Path, help="file with the original query")
    check.add_argument("new", type=Path, help="file with the rewritten query")
    check.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA, help="CREATE TABLE file you trust")
    check.add_argument("--seed", type=int, default=CheckSettings.seed)
    check.add_argument("--databases", type=positive_integer, default=CheckSettings.database_count)

    workload = commands.add_parser("workload", help="run queries and record how long they take")
    workload.add_argument("folder", type=Path, help="folder with .sql files")
    workload.add_argument("--database", default=DEFAULT_DATABASE)
    workload.add_argument("--timeout-seconds", type=positive_integer, default=60)
    workload.add_argument("--only", default="", help="run only queries whose name contains this text")

    diagnose = commands.add_parser("diagnose", help="list the slowest recorded queries")
    diagnose.add_argument("--database", default=DEFAULT_DATABASE)
    diagnose.add_argument("--top", type=positive_integer, default=10)
    return parser


def positive_integer(text: str) -> int:
    number = int(text)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def format_result(result: CheckResult) -> str:
    lines = [str(result.label), f"Reason: {result.reason}"]
    if result.label is Label.NO_DIFFERENCE_FOUND:
        lines.append("Testing cannot prove that two queries are equal.")
    if result.failing_example is not None:
        lines.append(format_example(result.failing_example))
    return "\n".join(lines)


def format_example(example: FailingExample) -> str:
    lines = ["", "Smallest failing example found:"]
    for table_name, rows in example.database.items():
        if rows:
            lines += format_rows(table_name, tuple(rows[0]), [tuple(row.values()) for row in rows])
        else:
            lines += [f"  {table_name}: empty"]
    lines += ["", *format_rows("old query returns", example.old_columns, example.old_rows)]
    lines += format_rows("new query returns", example.new_columns, example.new_rows)
    lines += ["", f"Found with seed {example.seed}, database {example.database_number}."]
    return "\n".join(lines)


def format_rows(title: str, columns: tuple[str, ...], rows: list[tuple[Any, ...]]) -> list[str]:
    lines = [f"  {title} ({', '.join(columns)}):"]
    if not rows:
        lines.append("    no rows")
    for row in rows:
        lines.append("    " + ", ".join(format_value(value) for value in row))
    return lines


def format_value(value: Any) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, str):
        return f"'{value}'"
    return str(value)


if __name__ == "__main__":
    sys.exit(main())
