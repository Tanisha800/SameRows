"""Step 3: invents small, tricky databases.

Wrong rewrites usually differ only in special situations: a NULL, a duplicate, an empty
table, or a value exactly on a boundary. Random data rarely contains those, so we choose
values from short lists. Short lists also make joins match and duplicates common.

Postgres enforces the constraints: we propose a row, and skip it if Postgres refuses it.
"""

import random
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlglot import exp

from samerows.check.models import CannotCheck, Database, Row
from samerows.check.schema_reader import Column, Schema, Table

INTEGER_TYPES = {"int2", "int4", "int8"}
TEXT_TYPES = {"text", "varchar", "bpchar"}

ATTEMPTS_PER_ROW = 4
COPY_ROW_PROBABILITY = 0.25
PREFER_COLUMN_CONSTANT_PROBABILITY = 0.6

# Tries to insert a row. Returns the row as stored, or None if a constraint refused it.
InsertRow = Callable[[Table, Row], Row | None]


@dataclass
class Constants:
    """Values written in the queries or in CHECK constraints, kept as text."""

    everywhere: set[str] = field(default_factory=set)
    by_column: dict[str, set[str]] = field(default_factory=dict)

    def add(self, value: str, column_names: set[str]) -> None:
        self.everywhere.add(value)
        for name in column_names:
            self.by_column.setdefault(name, set()).add(value)


@dataclass(frozen=True)
class DatabaseShape:
    empty_tables: frozenset[str]
    null_probability: float
    max_rows: int


def collect_constants(queries: list[exp.Query], schema: Schema) -> Constants:
    constants = Constants()
    for query in queries:
        for literal in query.find_all(exp.Literal):
            value = f"-{literal.this}" if isinstance(literal.parent, exp.Neg) else literal.this
            # In `total > 100`, 100 matters most for the column `total`.
            comparison = literal.find_ancestor(exp.Predicate)
            columns = comparison.find_all(exp.Column) if comparison else []
            constants.add(value, {column.name for column in columns})
    for table in schema.values():
        for check in table.checks:
            for value in constants_in_check(check.definition):
                constants.add(value, set(check.columns))
    return constants


def constants_in_check(definition: str) -> list[str]:
    quoted = [text.replace("''", "'") for text in re.findall(r"'((?:[^']|'')*)'", definition)]
    without_quoted = re.sub(r"'(?:[^']|'')*'", " ", definition)
    return quoted + re.findall(r"(?<![\w.])-?\d+(?:\.\d+)?", without_quoted)


def choose_shape(database_number: int, tables: list[Table], max_rows: int, rng: random.Random) -> DatabaseShape:
    """The first databases cover the empty cases for certain; the rest are random."""
    if database_number == 0:
        return DatabaseShape(frozenset(table.name for table in tables), 0.0, max_rows)
    if database_number <= len(tables):
        only_empty_table = tables[database_number - 1].name
        return DatabaseShape(frozenset({only_empty_table}), 0.3, max_rows)
    randomly_empty = frozenset(table.name for table in tables if rng.random() < 0.05)
    return DatabaseShape(randomly_empty, rng.choice([0.0, 0.2, 0.5]), max_rows)


def fill_database(
    tables: list[Table],
    shape: DatabaseShape,
    constants: Constants,
    rng: random.Random,
    insert_row: InsertRow,
) -> Database:
    """Fill the tables (parents first) and return the rows Postgres accepted."""
    database: Database = {table.name: [] for table in tables}
    for table in tables:
        if table.name in shape.empty_tables:
            continue
        for _ in range(rng.randint(1, shape.max_rows)):
            stored_row = insert_one_row(table, database, shape, constants, rng, insert_row)
            if stored_row is not None:
                database[table.name].append(stored_row)
    return database


def insert_one_row(
    table: Table,
    database: Database,
    shape: DatabaseShape,
    constants: Constants,
    rng: random.Random,
    insert_row: InsertRow,
) -> Row | None:
    for _ in range(ATTEMPTS_PER_ROW):
        row = propose_row(table, database, shape.null_probability, constants, rng)
        if row is None:
            return None
        stored_row = insert_row(table, row)
        if stored_row is not None:
            return stored_row
    return None


def propose_row(
    table: Table,
    database: Database,
    null_probability: float,
    constants: Constants,
    rng: random.Random,
) -> Row | None:
    """Invent a row, or return None if a required parent row does not exist."""
    key_columns = {name for key in table.unique_keys for name in key}
    row_to_copy = None
    if database[table.name] and rng.random() < COPY_ROW_PROBABILITY:
        row_to_copy = rng.choice(database[table.name])

    row: Row = {}
    for column in table.columns:
        if column.is_generated:
            continue
        if row_to_copy is not None and column.name not in key_columns:
            row[column.name] = row_to_copy[column.name]  # creates duplicates and ties
        elif column.nullable and rng.random() < null_probability:
            row[column.name] = None
        else:
            row[column.name] = choose_value(column, column.name in key_columns, constants, rng)

    if row_to_copy is None and not copy_parent_keys(table, row, database, rng):
        return None
    if row_to_copy is not None and not copy_parent_keys(table, row, database, rng, key_columns):
        return None
    return row


def copy_parent_keys(
    table: Table,
    row: Row,
    database: Database,
    rng: random.Random,
    only_columns: set[str] | None = None,
) -> bool:
    """Point foreign keys at existing parent rows. Return False if that is impossible."""
    columns_by_name = {column.name: column for column in table.columns}
    for foreign_key in table.foreign_keys:
        if only_columns is not None and not set(foreign_key.columns) & only_columns:
            continue
        if any(row[name] is None for name in foreign_key.columns):
            continue  # a NULL foreign key needs no parent
        parent_rows = database[foreign_key.parent_table]
        if parent_rows:
            parent = rng.choice(parent_rows)
            for name, parent_name in zip(foreign_key.columns, foreign_key.parent_columns):
                row[name] = parent[parent_name]
            continue
        nullable_names = [name for name in foreign_key.columns if columns_by_name[name].nullable]
        if not nullable_names:
            return False
        for name in nullable_names:
            row[name] = None
    return True


def choose_value(column: Column, is_key: bool, constants: Constants, rng: random.Random) -> Any:
    related_values = values_near(column.type_name, constants.by_column.get(column.name, set()))
    if related_values and rng.random() < PREFER_COLUMN_CONSTANT_PROBABILITY:
        return rng.choice(related_values)
    general_values = basic_values(column.type_name, is_key) + values_near(
        column.type_name, constants.everywhere
    )
    return rng.choice(general_values)


def basic_values(type_name: str, is_key: bool) -> list[Any]:
    # Keys must be unique, so they get a longer list to avoid constant conflicts.
    if type_name in INTEGER_TYPES:
        return list(range(1, 9)) if is_key else [-1, 0, 1, 2, 3]
    if type_name == "numeric":
        return [Decimal(text) for text in ("-1", "0", "0.5", "1", "2", "10")]
    if type_name in TEXT_TYPES:
        return ["", "a", "A", "b"] + ([f"key{number}" for number in range(6)] if is_key else [])
    if type_name == "bool":
        return [True, False]
    if type_name == "date":
        return [date(2023, 12, 31), date(2024, 1, 1), date(2024, 1, 2), date(2024, 2, 29)]
    if type_name == "timestamp":
        return [datetime(2023, 12, 31, 23, 59, 59), datetime(2024, 1, 1), datetime(2024, 1, 1, 12)]
    raise CannotCheck(f"column type {type_name} is not supported yet")


def values_near(type_name: str, constants: set[str]) -> list[Any]:
    """Each constant plus its neighbours: for 100, also 99 and 101."""
    values: list[Any] = []
    for text in sorted(constants):  # sets have no fixed order; sorting keeps runs repeatable
        values.extend(neighbours(type_name, text))
    return values


def neighbours(type_name: str, text: str) -> list[Any]:
    try:
        if type_name in INTEGER_TYPES:
            number = int(Decimal(text))
            return [number - 1, number, number + 1]
        if type_name == "numeric":
            amount = Decimal(text)
            return [amount - 1, amount - Decimal("0.01"), amount, amount + Decimal("0.01"), amount + 1]
        if type_name == "date":
            day = datetime.fromisoformat(text).date()
            return [day - timedelta(days=1), day, day + timedelta(days=1)]
        if type_name == "timestamp":
            moment = datetime.fromisoformat(text)
            return [moment - timedelta(seconds=1), moment, moment + timedelta(seconds=1)]
    except (InvalidOperation, ValueError, OverflowError):
        return []  # this constant belongs to a column of another type
    if type_name in TEXT_TYPES:
        # For a LIKE pattern such as 'ab%', the text without wildcards is what matches.
        return [text, text.replace("%", "").replace("_", "a")]
    return []
