import random
from collections import Counter
from collections.abc import Iterator
from decimal import Decimal

import pytest

from samerows.check.data_generator import choose_shape, collect_constants, constants_in_check, fill_database
from samerows.check.models import Database
from samerows.check.query_validation import parse_query
from samerows.check.sandbox import Sandbox
from samerows.check.schema_reader import read_schema, tables_in_insert_order
from samerows.settings import load_database_settings

QUERY = "SELECT id FROM orders WHERE total > 100"


@pytest.fixture(scope="module")
def sandbox(schema_sql: str) -> Iterator[Sandbox]:
    with Sandbox(load_database_settings(), schema_sql, statement_timeout_ms=2_000, max_result_rows=100) as open_sandbox:
        yield open_sandbox


def generate_databases(sandbox: Sandbox, count: int, seed: int = 1) -> list[Database]:
    schema = read_schema(sandbox.admin)
    tables = tables_in_insert_order(set(schema), schema)
    constants = collect_constants([parse_query(QUERY)], schema)
    databases = []
    for number in range(count):
        rng = random.Random(f"{seed}:{number}")
        shape = choose_shape(number, tables, 5, rng)
        sandbox.clear_tables(tables)
        databases.append(fill_database(tables, shape, constants, rng, sandbox.try_insert))
        sandbox.commit()
    return databases


def test_same_seed_gives_same_databases(sandbox: Sandbox) -> None:
    assert generate_databases(sandbox, 20) == generate_databases(sandbox, 20)
    assert generate_databases(sandbox, 20) != generate_databases(sandbox, 20, seed=2)


def test_databases_contain_the_tricky_cases(sandbox: Sandbox) -> None:
    databases = generate_databases(sandbox, 60)
    orders = [row for database in databases for row in database["orders"]]

    assert all(rows == [] for rows in databases[0].values())
    assert any(database["orders"] == [] and database["customers"] for database in databases)
    assert any(row["customer_id"] is None for row in orders)
    totals = {row["total"] for row in orders}
    assert {None, Decimal(99), Decimal(100), Decimal(101)} <= totals

    def has_repeated_city(database: Database) -> bool:
        cities = Counter(row["city"] for row in database["customers"] if row["city"] is not None)
        return any(count > 1 for count in cities.values())

    assert any(has_repeated_city(database) for database in databases)


def test_constants_are_read_from_check_constraints() -> None:
    definition = "CHECK ((status = ANY (ARRAY['paid'::text, 'it''s'::text])) AND (total > '-5'::integer))"
    assert constants_in_check(definition) == ["paid", "it's", "-5"]
    assert constants_in_check("CHECK ((price >= (0)::numeric))") == ["0"]
