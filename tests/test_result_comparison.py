from decimal import Decimal
from typing import Any

import pytest

from samerows.check.models import CannotCheck, QueryResult
from samerows.check.query_validation import parse_query
from samerows.check.result_comparison import build_order_probe, find_difference, find_tie_group_sizes

INTEGER = 23
NUMERIC = 1700
FLOAT = 701


def result(
    rows: list[tuple[Any, ...]], names: tuple[str, ...] = ("a",), type_id: int = INTEGER
) -> QueryResult:
    return QueryResult(names, (type_id,) * len(names), rows)


def test_row_order_is_ignored_without_order_by() -> None:
    assert find_difference(result([(1,), (2,)]), result([(2,), (1,)]), None) is None


def test_duplicates_count() -> None:
    assert find_difference(result([(1,), (1,)]), result([(1,)]), None) is not None
    assert find_difference(result([(1,), (1,), (2,)]), result([(1,), (2,), (2,)]), None) is not None


def test_null_equals_null_but_not_zero() -> None:
    assert find_difference(result([(None,)]), result([(None,)]), None) is None
    assert find_difference(result([(None,)]), result([(0,)]), None) is not None


def test_numeric_scale_does_not_matter() -> None:
    old = result([(Decimal("1.0"),)], type_id=NUMERIC)
    new = result([(Decimal("1.00"),)], type_id=NUMERIC)
    assert find_difference(old, new, None) is None


def test_column_names_and_types_must_match_even_without_rows() -> None:
    assert find_difference(result([]), result([], names=("b",)), None) is not None
    assert find_difference(result([]), result([], type_id=NUMERIC), None) is not None


def test_float_output_is_refused() -> None:
    with pytest.raises(CannotCheck):
        find_difference(result([], type_id=FLOAT), result([], type_id=FLOAT), None)


def test_ties_may_swap_but_groups_may_not() -> None:
    names = ("day", "id")
    old = result([(1, 1), (1, 2), (2, 3)], names)
    tie_group_sizes = [2, 1]

    assert find_difference(old, result([(1, 2), (1, 1), (2, 3)], names), tie_group_sizes) is None
    assert find_difference(old, result([(1, 1), (2, 3), (1, 2)], names), tie_group_sizes) is not None


def test_sort_key_that_is_not_in_the_output() -> None:
    probe = build_order_probe(parse_query("SELECT id FROM orders ORDER BY total, status DESC"))
    assert probe is not None
    probe_result = result(
        [(1, 10, 5), (2, 10, 5), (3, 10, 4)], ("id", "samerows_sort_key_1", "samerows_sort_key_2")
    )

    assert find_tie_group_sizes(result([(2,), (1,), (3,)], ("id",)), probe, probe_result) == [2, 1]


def test_no_probe_without_top_level_order_by() -> None:
    assert build_order_probe(parse_query("SELECT id FROM (SELECT id FROM orders ORDER BY id) o")) is None
