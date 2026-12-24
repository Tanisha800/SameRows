import pytest

from samerows.check.determinism import check_is_deterministic
from samerows.check.models import CannotCheck
from samerows.check.query_validation import parse_query
from samerows.check.schema_reader import Column, Schema, Table


def build_table(name: str, columns: list[tuple[str, bool]], keys: list[tuple[str, ...]]) -> Table:
    return Table(name, [Column(column, "int4", nullable, False) for column, nullable in columns], keys)


SCHEMA: Schema = {
    "customers": build_table(
        "customers", [("id", False), ("email", True), ("city", True)], [("id",), ("email",)]
    ),
    "orders": build_table(
        "orders", [("id", False), ("customer_id", True), ("total", True)], [("id",)]
    ),
}


@pytest.mark.parametrize(
    "query",
    [
        "SELECT id FROM orders",
        "SELECT id FROM orders ORDER BY id LIMIT 3",
        "SELECT total FROM orders ORDER BY total DESC, id LIMIT 3 OFFSET 1",
        "SELECT id, total FROM orders ORDER BY 1 LIMIT 3",
        "SELECT id AS order_id FROM orders ORDER BY order_id FETCH FIRST 3 ROWS ONLY",
        "SELECT c.id FROM customers c JOIN orders o ON o.customer_id = c.id ORDER BY c.id, o.id LIMIT 3",
        "SELECT city, COUNT(*) FROM customers GROUP BY city ORDER BY city LIMIT 3",
        "SELECT ROW_NUMBER() OVER (PARTITION BY total ORDER BY id) FROM orders",
        "SELECT RANK() OVER (ORDER BY total) FROM orders",
        "SELECT SUM(total) OVER (ORDER BY total) FROM orders",
    ],
)
def test_accepts_stable_queries(query: str) -> None:
    check_is_deterministic(parse_query(query), SCHEMA)


@pytest.mark.parametrize(
    "query",
    [
        "SELECT random() FROM orders",
        "SELECT now()",
        "SELECT CURRENT_DATE",
        "SELECT LOCALTIMESTAMP",
        "SELECT 'now'::timestamp",
        "SELECT id FROM orders WHERE total > 1 AND 'today' > '2024-01-01'",
        "SELECT id FROM orders LIMIT 3",
        "SELECT id FROM orders OFFSET 3",
        "SELECT id FROM orders ORDER BY total LIMIT 3",
        # email is UNIQUE but nullable, so several NULLs can tie
        "SELECT id FROM customers ORDER BY email LIMIT 3",
        # one customer can have several orders
        "SELECT c.id FROM customers c JOIN orders o ON o.customer_id = c.id ORDER BY c.id LIMIT 3",
        # `*` shifts the positions: column 2 is not id here
        "SELECT *, id FROM orders ORDER BY 2 LIMIT 3",
        # the CTE hides the real orders table, and its id repeats
        "WITH orders AS (SELECT 1 AS id FROM customers) SELECT id FROM orders ORDER BY id LIMIT 3",
        # the unstable LIMIT is inside a subquery
        "SELECT id FROM orders WHERE id IN (SELECT id FROM orders LIMIT 1)",
        "SELECT id FROM orders UNION SELECT id FROM customers ORDER BY id LIMIT 3",
        "SELECT DISTINCT ON (total) total, id FROM orders ORDER BY total",
        "SELECT ROW_NUMBER() OVER (ORDER BY total) FROM orders",
        "SELECT SUM(total) OVER (ORDER BY total ROWS UNBOUNDED PRECEDING) FROM orders",
        "SELECT city, COUNT(*) AS n FROM customers GROUP BY city ORDER BY n LIMIT 3",
    ],
)
def test_refuses_unstable_queries(query: str) -> None:
    with pytest.raises(CannotCheck):
        check_is_deterministic(parse_query(query), SCHEMA)
