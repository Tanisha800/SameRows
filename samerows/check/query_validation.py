"""Step 1: accept one read-only SELECT built from features we know are safe.

Functions and types are checked against lists of allowed ones. A list of forbidden ones
would silently let through anything we forgot. The database role is a second barrier:
it is read-only and not a superuser.
"""

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError
from sqlglot.optimizer.normalize_identifiers import normalize_identifiers

from samerows.check.models import CannotCheck

# Their results depend on time, randomness or the session. determinism.py explains each refusal.
UNSTABLE_FUNCTIONS: tuple[type[exp.Expression], ...] = (
    exp.Rand,
    exp.CurrentDate,
    exp.CurrentTime,
    exp.CurrentTimestamp,
    exp.Localtime,
    exp.Localtimestamp,
    exp.Uuid,
)

ALLOWED_FUNCTIONS: tuple[type[exp.Expression], ...] = (
    # sqlglot models these operators as functions
    exp.And, exp.Or, exp.Case, exp.If, exp.Cast, exp.Exists,
    # aggregates that do not depend on row order
    exp.Count, exp.Sum, exp.Avg, exp.Min, exp.Max,
    # window functions (determinism.py checks their ORDER BY)
    exp.RowNumber, exp.Rank, exp.DenseRank, exp.Lag, exp.Lead, exp.FirstValue, exp.LastValue,
    # plain value functions
    exp.Coalesce, exp.Nullif, exp.Greatest, exp.Least,
    exp.Abs, exp.Round, exp.Ceil, exp.Floor,
    exp.Lower, exp.Upper, exp.Length, exp.Trim, exp.Substring, exp.Concat,
    exp.Extract, exp.TimestampTrunc,
)

ALLOWED_CAST_TYPES = {
    exp.DType.SMALLINT, exp.DType.INT, exp.DType.BIGINT, exp.DType.DECIMAL,
    exp.DType.TEXT, exp.DType.VARCHAR, exp.DType.CHAR, exp.DType.BOOLEAN,
    exp.DType.DATE, exp.DType.TIMESTAMP, exp.DType.INTERVAL,
}

FORBIDDEN_PARTS: dict[type[exp.Expression], str] = {
    exp.Insert: "it changes data (INSERT)",
    exp.Update: "it changes data (UPDATE)",
    exp.Delete: "it changes data (DELETE)",
    exp.Merge: "it changes data (MERGE)",
    exp.Into: "SELECT INTO creates a table",
    exp.Lock: "FOR UPDATE / FOR SHARE locks rows",
    exp.TableSample: "TABLESAMPLE picks random rows",
    exp.Placeholder: "it contains a parameter instead of a real value",
    exp.Parameter: "it contains a parameter instead of a real value",
}

# Hidden columns that describe physical storage, which a correct rewrite may change.
SYSTEM_COLUMNS = {"ctid", "xmin", "xmax", "cmin", "cmax", "tableoid"}


def parse_query(sql: str) -> exp.Query:
    """Return the parsed query, or raise CannotCheck if it is not an allowed SELECT."""
    query = parse_single_select(sql)
    for node in query.walk():
        check_node_is_allowed(node)
    # Lower-case unquoted names, as Postgres does, so later steps can compare names directly.
    return normalize_identifiers(query, dialect="postgres")


def parse_single_select(sql: str) -> exp.Query:
    try:
        statements = [statement for statement in sqlglot.parse(sql, read="postgres") if statement]
    except SqlglotError as error:
        first_line = str(error).splitlines()[0]
        raise CannotCheck(f"the query could not be parsed: {first_line}") from error

    # sqlglot keeps a comment after the last ";" as its own Semicolon node.
    statements = [statement for statement in statements if not isinstance(statement, exp.Semicolon)]
    if len(statements) != 1:
        raise CannotCheck(f"expected one statement, found {len(statements)}")
    if not isinstance(statements[0], (exp.Select, exp.SetOperation)):
        raise CannotCheck("only a SELECT query is accepted")
    return statements[0]


def check_node_is_allowed(node: exp.Expression) -> None:
    for forbidden_type, reason in FORBIDDEN_PARTS.items():
        if isinstance(node, forbidden_type):
            raise CannotCheck(f"the query is not allowed: {reason}")

    if isinstance(node, exp.With) and node.args.get("recursive"):
        raise CannotCheck("WITH RECURSIVE is not supported yet")
    if isinstance(node, exp.Column) and node.name.lower() in SYSTEM_COLUMNS:
        raise CannotCheck(f"system column {node.name} is not supported")
    if isinstance(node, exp.Table):
        check_table_name(node)
    if isinstance(node, exp.Cast) and node.to.this not in ALLOWED_CAST_TYPES:
        raise CannotCheck(f"cast to {node.to.sql('postgres')} is not supported")
    if isinstance(node, exp.Func) and not isinstance(node, ALLOWED_FUNCTIONS + UNSTABLE_FUNCTIONS):
        name = node.name if isinstance(node, exp.Anonymous) else node.sql_name()
        raise CannotCheck(f"function {name.lower()} is not on the list of allowed functions")


def check_table_name(table: exp.Table) -> None:
    is_system_table = table.name.lower().startswith("pg_")
    if table.db.lower() not in ("", "public") or is_system_table:
        raise CannotCheck(f"table {table.sql('postgres')} is outside the public schema")
