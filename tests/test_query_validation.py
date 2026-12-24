import pytest

from samerows.check.models import CannotCheck
from samerows.check.query_validation import parse_query


@pytest.mark.parametrize(
    "query",
    [
        "SELECT id FROM orders",
        "SELECT id FROM orders;  -- trailing comment",
        "WITH paid AS (SELECT id FROM orders) SELECT id FROM paid",
        "SELECT city FROM customers UNION SELECT category FROM products",
        "SELECT lower(city), sum(id) FROM public.customers GROUP BY 1",
        "SELECT ';DROP TABLE orders' AS harmless_text FROM orders",
    ],
)
def test_accepts_read_only_selects(query: str) -> None:
    parse_query(query)


@pytest.mark.parametrize(
    ("query", "expected_reason"),
    [
        ("SELECT 1; SELECT 2", "one statement"),
        ("SELECT 1; DROP TABLE orders", "one statement"),
        ("", "one statement"),
        ("DELETE FROM orders", "only a SELECT"),
        ("DROP TABLE orders", "only a SELECT"),
        ("WITH d AS (DELETE FROM orders RETURNING *) SELECT * FROM d", "DELETE"),
        ("WITH d AS (UPDATE orders SET id = 1 RETURNING *) SELECT * FROM d", "UPDATE"),
        ("WITH d AS (INSERT INTO customers VALUES (1) RETURNING *) SELECT * FROM d", "INSERT"),
        ("SELECT * INTO copied FROM orders", "SELECT INTO"),
        ("SELECT * FROM orders FOR UPDATE", "FOR UPDATE"),
        ("SELECT * FROM (SELECT * FROM orders FOR SHARE) o", "FOR SHARE"),
        ("SELECT pg_sleep(10)", "pg_sleep"),
        ("SELECT PG_SLEEP(10)", "pg_sleep"),
        ("SELECT pg_catalog.pg_sleep(10)", "pg_sleep"),
        ("SELECT pg_read_file('/etc/passwd')", "pg_read_file"),
        ("SELECT lo_import('/etc/passwd')", "lo_import"),
        ("SELECT * FROM dblink('host=example.com', 'SELECT 1') AS t(id int)", "dblink"),
        ("SELECT set_config('statement_timeout', '0', false)", "set_config"),
        ("SELECT * FROM pg_authid", "outside the public schema"),
        ("SELECT * FROM information_schema.tables", "outside the public schema"),
        ("SELECT ctid FROM orders", "system column"),
        ("SELECT * FROM orders TABLESAMPLE SYSTEM (10)", "random rows"),
        ("SELECT * FROM orders WHERE id = $1", "parameter"),
        ("SELECT total::float8 FROM orders", "cast"),
        ("WITH RECURSIVE n AS (SELECT 1 AS i UNION ALL SELECT i + 1 FROM n) SELECT i FROM n", "RECURSIVE"),
        ("SELECT FROM WHERE", "parsed"),
    ],
)
def test_refuses_everything_else(query: str, expected_reason: str) -> None:
    with pytest.raises(CannotCheck, match=expected_reason):
        parse_query(query)
