"""Step 5: decides whether two results are the same.

SQL results have no order unless the query has a top-level ORDER BY, so rows are compared
as a multiset: order is ignored, but duplicates count.

With ORDER BY, rows that tie on the sort keys may appear in any order. Example, sorted by day:

    old: (Mon, 1) (Mon, 2) (Tue, 3)     tie groups: 2 rows, then 1 row
    new: (Mon, 2) (Mon, 1) (Tue, 3)     same: the first 2 rows match, then the next 1

So we split the new rows using the old query's tie groups, and compare group by group.
"""

from collections import Counter
from dataclasses import dataclass
from itertools import groupby
from typing import Any

from sqlglot import exp

from samerows.check.determinism import resolve_output_name
from samerows.check.models import CannotCheck, QueryResult

SortKey = int | str  # position in the output, or output column name

# bool, int8, int2, int4, text, char(n), varchar, date, timestamp, interval, numeric.
# Floats are left out: adding them in a different order can change the last digits.
COMPARABLE_TYPE_IDS = {16, 20, 21, 23, 25, 1042, 1043, 1082, 1114, 1186, 1700}


@dataclass(frozen=True)
class OrderProbe:
    """The old query, changed to also return its sort keys."""

    sql: str
    sort_keys: list[SortKey]
    extra_columns: int


def find_difference(
    old: QueryResult, new: QueryResult, tie_group_sizes: list[int] | None
) -> str | None:
    """Describe the first difference, or return None. Tie groups are None if order is irrelevant."""
    if old.column_names != new.column_names:
        return f"different columns: {list(old.column_names)} became {list(new.column_names)}"
    if old.column_types != new.column_types:
        return "a column has a different type"
    if not set(old.column_types) <= COMPARABLE_TYPE_IDS:
        raise CannotCheck("an output column has a type that cannot be compared reliably")
    if Counter(old.rows) != Counter(new.rows):
        return f"different rows: the old query returned {len(old.rows)}, the new one {len(new.rows)}"
    if tie_group_sizes is not None and not has_same_order(old.rows, new.rows, tie_group_sizes):
        return "same rows, but in the wrong order"
    return None


def has_same_order(
    old_rows: list[tuple[Any, ...]], new_rows: list[tuple[Any, ...]], tie_group_sizes: list[int]
) -> bool:
    start = 0
    for size in tie_group_sizes:
        end = start + size
        if Counter(old_rows[start:end]) != Counter(new_rows[start:end]):
            return False
        start = end
    return True


def build_order_probe(query: exp.Query) -> OrderProbe | None:
    """Return None if the query has no top-level ORDER BY."""
    order = query.args.get("order")
    if order is None:
        return None

    probe = query.copy()
    sort_keys: list[SortKey] = []
    extra_columns = 0
    for item in order.expressions:
        key = item.this
        if isinstance(key, exp.Literal) and not key.is_string:
            sort_keys.append(int(key.this) - 1)
        elif isinstance(query, exp.Select):
            # The sort key may not be in the output, so add it as an extra column at the end.
            extra_columns += 1
            sort_keys.append(-extra_columns)
            resolved_key = resolve_output_name(key, query).copy()
            probe.select(
                exp.alias_(resolved_key, f"samerows_sort_key_{extra_columns}"), copy=False
            )
        else:
            sort_keys.append(key.name)  # UNION can only be sorted by its output columns

    # Extra column 1 was added first, so it is the furthest from the end.
    sort_keys = [
        -(extra_columns + 1 + key) if isinstance(key, int) and key < 0 else key for key in sort_keys
    ]
    return OrderProbe(probe.sql("postgres"), sort_keys, extra_columns)


def find_tie_group_sizes(old: QueryResult, probe: OrderProbe, probe_result: QueryResult) -> list[int]:
    """Count how many neighbouring rows share the same sort keys."""
    output_width = len(probe_result.column_names) - probe.extra_columns
    probe_rows = [row[:output_width] for row in probe_result.rows]
    if Counter(probe_rows) != Counter(old.rows):
        raise CannotCheck("the row order of the old query could not be worked out")

    positions = [
        probe_result.column_names.index(key) if isinstance(key, str) else key
        for key in probe.sort_keys
    ]
    sort_values = [tuple(row[position] for position in positions) for row in probe_result.rows]
    return [len(list(group)) for _, group in groupby(sort_values)]
