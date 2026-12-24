"""Step 2: refuse queries whose result can change even when the data does not.

Comparing two runs of such a query proves nothing. Example: LIMIT 2 with ORDER BY price,
when three products share the lowest price. Postgres may return any two of them.

The rules are cautious: when unsure, a query counts as unstable. That can refuse a valid
query, but it cannot approve a wrong rewrite.
"""

import re

from sqlglot import exp

from samerows.check.models import CannotCheck
from samerows.check.query_validation import UNSTABLE_FUNCTIONS
from samerows.check.schema_reader import Schema

# Postgres turns these strings into the current time when they are used as dates.
TIME_WORDS = re.compile(r"\b(now|today|tomorrow|yesterday)\b", re.IGNORECASE)

# Tied rows change what these window functions return.
ORDER_SENSITIVE_WINDOW_FUNCTIONS = (exp.RowNumber, exp.Lag, exp.Lead, exp.FirstValue, exp.LastValue)


def check_is_deterministic(query: exp.Query, schema: Schema) -> None:
    """Raise CannotCheck if the same data could give different results."""
    for node in query.walk():
        if isinstance(node, UNSTABLE_FUNCTIONS):
            raise CannotCheck(f"{node.sql('postgres')} changes between runs")
        if isinstance(node, exp.Literal) and node.is_string and TIME_WORDS.search(node.this):
            raise CannotCheck(f"the value '{node.this}' may mean the current time")
        if isinstance(node, exp.Distinct) and node.args.get("on"):
            raise CannotCheck("DISTINCT ON may keep any one of several tied rows")
        if isinstance(node, exp.Query) and (node.args.get("limit") or node.args.get("offset")):
            check_limit(node, schema)
        if isinstance(node, exp.Window):
            check_window(node, schema)


def check_limit(query: exp.Query, schema: Schema) -> None:
    order = query.args.get("order")
    if isinstance(query, exp.Select) and order is not None:
        sort_keys = [resolve_output_name(item.this, query) for item in order.expressions]
        if is_unique_order(query, sort_keys, schema):
            return
    raise CannotCheck("LIMIT/OFFSET without an ORDER BY that is known to be unique")


def check_window(window: exp.Window, schema: Schema) -> None:
    frame = window.args.get("spec")
    counts_rows = frame is not None and frame.args.get("kind") != "RANGE"
    is_order_sensitive = window.this.find(*ORDER_SENSITIVE_WINDOW_FUNCTIONS) is not None
    if not counts_rows and not is_order_sensitive:
        return

    select = window.find_ancestor(exp.Select)
    order = window.args.get("order")
    if select is not None and order is not None:
        # Order only has to be unique inside a partition, so partition columns count too.
        sort_keys = [item.this for item in order.expressions] + window.args.get("partition_by", [])
        if is_unique_order(select, sort_keys, schema):
            return
    raise CannotCheck("a window function depends on row order, but its ORDER BY is not known to be unique")


def resolve_output_name(sort_key: exp.Expression, select: exp.Select) -> exp.Expression:
    """Replace `ORDER BY 1` or `ORDER BY alias` with the expression it refers to."""
    if isinstance(sort_key, exp.Literal) and not sort_key.is_string:
        position = int(sort_key.this) - 1
        # `*` stands for several columns, so positions no longer match our list.
        has_star = any(output.is_star for output in select.expressions)
        if not has_star and 0 <= position < len(select.expressions):
            return select.expressions[position].unalias()
    if isinstance(sort_key, exp.Column) and not sort_key.table:
        for output in select.expressions:
            if output.alias_or_name == sort_key.name:
                return output.unalias()
    return sort_key


def is_unique_order(select: exp.Select, sort_keys: list[exp.Expression], schema: Schema) -> bool:
    """Can two rows produced by this SELECT never tie on all sort keys?"""
    group = select.args.get("group")
    if group is not None:
        return sorts_by_every_group_key(group, sort_keys)
    return sorts_by_a_key_of_every_table(select, sort_keys, schema)


def sorts_by_every_group_key(group: exp.Group, sort_keys: list[exp.Expression]) -> bool:
    # GROUP BY gives one row per combination of group keys.
    if any(group.args.get(kind) for kind in ("rollup", "cube", "grouping_sets")):
        return False
    group_keys = {key.sql("postgres") for key in group.expressions}
    # Only column names are compared: a number such as GROUP BY 1 is not resolved here.
    if not all(isinstance(key, exp.Column) for key in group.expressions):
        return False
    return group_keys <= {key.sql("postgres") for key in sort_keys}


def sorts_by_a_key_of_every_table(
    select: exp.Select, sort_keys: list[exp.Expression], schema: Schema
) -> bool:
    # A joined row is identified by the rows it was built from, so we need a key of each table.
    tables = tables_in_from_clause(select, schema)
    if not tables:
        return False

    sorted_columns: dict[str, set[str]] = {alias: set() for alias in tables}
    for key in sort_keys:
        if not isinstance(key, exp.Column):
            continue
        for alias, table_name in tables.items():
            belongs_to_table = key.table == alias or (not key.table and len(tables) == 1)
            if belongs_to_table and key.name in schema[table_name].column_names:
                sorted_columns[alias].add(key.name)

    return all(
        any(set(key) <= sorted_columns[alias] for key in schema[table_name].never_null_keys)
        for alias, table_name in tables.items()
    )


def tables_in_from_clause(select: exp.Select, schema: Schema) -> dict[str, str]:
    """Map alias -> table name. Empty if any source is not a plain table we know."""
    from_clause = select.args.get("from_")
    if from_clause is None or select.args.get("laterals"):
        return {}
    cte_names = {cte.alias for cte in select.root().find_all(exp.CTE)}

    tables: dict[str, str] = {}
    for source in [from_clause.this] + [join.this for join in select.args.get("joins") or []]:
        is_plain_table = isinstance(source, exp.Table) and not source.args.get("joins")
        if not is_plain_table or source.name in cte_names or source.name not in schema:
            return {}
        tables[source.alias_or_name] = source.name
    return tables
