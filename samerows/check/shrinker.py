"""Step 6: makes a failing example as small as it can.

Remove one row at a time and keep the removal if the queries still differ. Stop when no
single row can be removed. A smaller example might exist, so never call it "the smallest".
"""

from collections.abc import Callable

from samerows.check.models import Database


def shrink_database(database: Database, still_differs: Callable[[Database], bool]) -> Database:
    current = database
    while True:
        smaller = remove_one_row(current, still_differs)
        if smaller is None:
            return current
        current = smaller


def remove_one_row(database: Database, still_differs: Callable[[Database], bool]) -> Database | None:
    # Tables are listed parents first. Start with children, since a parent row cannot be
    # removed while a child still points at it.
    for table_name in reversed(list(database)):
        rows = database[table_name]
        for index in range(len(rows)):
            candidate = database | {table_name: rows[:index] + rows[index + 1 :]}
            if still_differs(candidate):
                return candidate
    return None
