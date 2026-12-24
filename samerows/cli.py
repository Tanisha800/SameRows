"""Command line: samerows check old.sql new.sql

Exit codes: 0 no difference found, 1 rejected, 2 wrong usage, 3 cannot check.
"""

import argparse
import sys
from pathlib import Path
from typing import Any

from samerows.checker import check_queries
from samerows.models import CheckResult, CheckSettings, FailingExample, Label

EXIT_CODES = {Label.NO_DIFFERENCE_FOUND: 0, Label.REJECTED: 1, Label.CANNOT_CHECK: 3}
DEFAULT_SCHEMA = Path(__file__).resolve().parent.parent / "db" / "sample_schema.sql"


def main(arguments: list[str] | None = None) -> int:
    parser = build_parser()
    options = parser.parse_args(arguments)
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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="samerows", description="Faster Postgres queries. Same rows.")
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="look for a database where two queries differ")
    check.add_argument("old", type=Path, help="file with the original query")
    check.add_argument("new", type=Path, help="file with the rewritten query")
    check.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA, help="CREATE TABLE file you trust")
    check.add_argument("--seed", type=int, default=CheckSettings.seed)
    check.add_argument("--databases", type=positive_integer, default=CheckSettings.database_count)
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
