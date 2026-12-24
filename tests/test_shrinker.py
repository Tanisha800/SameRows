from samerows.check.models import Database
from samerows.check.shrinker import shrink_database


def test_keeps_only_the_rows_that_matter() -> None:
    database: Database = {
        "customers": [{"id": 1}, {"id": 2}, {"id": 3}],
        "orders": [{"id": 1, "customer_id": 2}, {"id": 2, "customer_id": 3}],
    }

    def still_differs(candidate: Database) -> bool:
        customer_ids = {row["id"] for row in candidate["customers"]}
        order_customers = {row["customer_id"] for row in candidate["orders"]}
        is_valid = order_customers <= customer_ids
        return is_valid and 2 in order_customers

    assert shrink_database(database, still_differs) == {
        "customers": [{"id": 2}],
        "orders": [{"id": 1, "customer_id": 2}],
    }


def test_returns_the_original_when_nothing_can_be_removed() -> None:
    database: Database = {"customers": [{"id": 1}]}
    assert shrink_database(database, lambda candidate: False) == database
