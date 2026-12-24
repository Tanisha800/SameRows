"""Reads tables, column types and constraints from Postgres's own catalog.

Asking Postgres is more reliable than parsing CREATE TABLE statements ourselves.
"""

from dataclasses import dataclass, field

import psycopg
from sqlglot import exp

from samerows.check.models import CannotCheck


@dataclass(frozen=True)
class Column:
    name: str
    type_name: str  # Postgres's short name, for example int4 or numeric
    nullable: bool
    is_generated: bool  # GENERATED ALWAYS AS (...) STORED: Postgres fills it in


@dataclass(frozen=True)
class ForeignKey:
    columns: tuple[str, ...]
    parent_table: str
    parent_columns: tuple[str, ...]


@dataclass(frozen=True)
class CheckConstraint:
    columns: tuple[str, ...]
    definition: str


@dataclass
class Table:
    name: str
    columns: list[Column] = field(default_factory=list)
    unique_keys: list[tuple[str, ...]] = field(default_factory=list)
    foreign_keys: list[ForeignKey] = field(default_factory=list)
    checks: list[CheckConstraint] = field(default_factory=list)

    @property
    def column_names(self) -> set[str]:
        return {column.name for column in self.columns}

    @property
    def never_null_keys(self) -> list[tuple[str, ...]]:
        # A UNIQUE column that allows NULL may hold many NULLs, so it does not identify a row.
        nullable_columns = {column.name for column in self.columns if column.nullable}
        return [key for key in self.unique_keys if not nullable_columns & set(key)]


Schema = dict[str, Table]

COLUMNS_SQL = """
SELECT c.relname, a.attname, t.typname, NOT a.attnotnull, a.attgenerated <> ''
FROM pg_class c
JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
JOIN pg_type t ON t.oid = a.atttypid
WHERE c.relnamespace = 'public'::regnamespace AND c.relkind = 'r'
ORDER BY c.relname, a.attnum
"""

# Partial and expression indexes are left out: they do not make plain columns unique.
UNIQUE_KEYS_SQL = """
SELECT c.relname,
       ARRAY(SELECT a.attname::text
             FROM unnest(i.indkey::int2[]) WITH ORDINALITY AS k(attnum, position)
             JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum = k.attnum
             WHERE k.position <= i.indnkeyatts
             ORDER BY k.position)
FROM pg_index i
JOIN pg_class c ON c.oid = i.indrelid
WHERE c.relnamespace = 'public'::regnamespace
  AND i.indisunique AND i.indpred IS NULL AND i.indexprs IS NULL
ORDER BY c.relname, i.indexrelid
"""

# confrelid is 0 for CHECK constraints, so parent_table is NULL for them.
CONSTRAINTS_SQL = """
SELECT c.relname, con.contype::text, parent.relname, pg_get_constraintdef(con.oid),
       ARRAY(SELECT a.attname::text
             FROM unnest(con.conkey) WITH ORDINALITY AS k(attnum, position)
             JOIN pg_attribute a ON a.attrelid = con.conrelid AND a.attnum = k.attnum
             ORDER BY k.position),
       ARRAY(SELECT a.attname::text
             FROM unnest(con.confkey) WITH ORDINALITY AS k(attnum, position)
             JOIN pg_attribute a ON a.attrelid = con.confrelid AND a.attnum = k.attnum
             ORDER BY k.position)
FROM pg_constraint con
JOIN pg_class c ON c.oid = con.conrelid
LEFT JOIN pg_class parent ON parent.oid = con.confrelid
WHERE c.relnamespace = 'public'::regnamespace AND con.contype IN ('f', 'c')
ORDER BY c.relname, con.oid
"""


def read_schema(connection: psycopg.Connection) -> Schema:
    schema: Schema = {}
    for table, name, type_name, nullable, is_generated in connection.execute(COLUMNS_SQL):
        schema.setdefault(table, Table(table)).columns.append(
            Column(name, type_name, nullable, is_generated)
        )
    for table, columns in connection.execute(UNIQUE_KEYS_SQL):
        if table in schema:
            schema[table].unique_keys.append(tuple(columns))
    for table, kind, parent, definition, columns, parent_columns in connection.execute(CONSTRAINTS_SQL):
        if table not in schema:
            continue
        if kind == "f":
            schema[table].foreign_keys.append(
                ForeignKey(tuple(columns), parent, tuple(parent_columns))
            )
        else:
            schema[table].checks.append(CheckConstraint(tuple(columns), definition))
    return schema


def find_used_tables(queries: list[exp.Query], schema: Schema) -> set[str]:
    """Names of the real tables the queries read."""
    used_tables: set[str] = set()
    for query in queries:
        cte_names = {cte.alias for cte in query.find_all(exp.CTE)}
        for table in query.find_all(exp.Table):
            if table.name in schema:
                # Also true when a CTE has the same name as a table. Filling a table
                # that turns out to be unused does no harm.
                used_tables.add(table.name)
            elif table.name not in cte_names:
                raise CannotCheck(f"{table.name} is not a table in the schema")
    return used_tables


def tables_in_insert_order(used_tables: set[str], schema: Schema) -> list[Table]:
    """The used tables plus the parents their foreign keys need, with parents first."""
    ordered: list[Table] = []
    in_progress: set[str] = set()

    def visit(name: str) -> None:
        if name in {table.name for table in ordered}:
            return
        if name in in_progress:
            raise CannotCheck(f"tables with circular foreign keys are not supported ({name})")
        if name not in schema:
            raise CannotCheck(f"{name} is not an ordinary table in the public schema")
        in_progress.add(name)
        for foreign_key in schema[name].foreign_keys:
            if foreign_key.parent_table != name:  # a table may refer to itself
                visit(foreign_key.parent_table)
        ordered.append(schema[name])

    for name in sorted(used_tables):
        visit(name)
    return ordered
