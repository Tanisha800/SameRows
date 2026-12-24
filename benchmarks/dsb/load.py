"""Creates the `dsb` database and loads the generated files. Run with: make dsb

Only primary keys are created. DSB ships 56 extra indexes, but we leave them out so that
index suggestions have something to find.
"""

import sys
import time
from concurrent.futures import ThreadPoolExecutor

from psycopg import sql

from samerows.connections import connect_as_admin
from samerows.settings import DatabaseSettings, load_database_settings

DATABASE = "dsb"
DATA_FOLDER = "/dsb_data"  # inside the Postgres container
NOT_GENERATED = {"dbgen_version"}  # a table about the generator itself, not used by any query
PARALLEL_LOADS = 3


def main() -> int:
    settings = load_database_settings()
    if database_exists(settings):
        print(f"Database {DATABASE} already exists, so nothing was loaded.")
        return 0

    started = time.perf_counter()
    try:
        create_database(settings)
        tables = create_tables(settings)
        with ThreadPoolExecutor(PARALLEL_LOADS) as pool:
            row_counts = list(pool.map(lambda table: load_table(settings, table), tables))
        for table, row_count in zip(tables, row_counts):
            print(f"  {table:<24}{row_count:>12,} rows")
        finish(settings)
    except BaseException:
        drop_database(settings)  # a half-loaded database would look complete on the next run
        raise
    print(f"Loaded in {time.perf_counter() - started:.0f} seconds.")
    return 0


def database_exists(settings: DatabaseSettings) -> bool:
    with connect_as_admin(settings, "samerows") as admin:
        return admin.execute("SELECT 1 FROM pg_database WHERE datname = %s", [DATABASE]).fetchone() is not None


def create_database(settings: DatabaseSettings) -> None:
    with connect_as_admin(settings, "samerows", autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(DATABASE)))
        admin.execute(
            sql.SQL("REVOKE TEMPORARY ON DATABASE {} FROM PUBLIC").format(sql.Identifier(DATABASE))
        )


def drop_database(settings: DatabaseSettings) -> None:
    with connect_as_admin(settings, "samerows", autocommit=True) as admin:
        admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(DATABASE)))


def create_tables(settings: DatabaseSettings) -> list[str]:
    with connect_as_admin(settings, DATABASE) as admin:
        row = admin.execute("SELECT pg_read_file(%s)", [f"{DATA_FOLDER}/create_tables.sql"]).fetchone()
        assert row is not None
        admin.execute(row[0])
        names = admin.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY 1")
        return [name for (name,) in names if name not in NOT_GENERATED]


def load_table(settings: DatabaseSettings, table: str) -> int:
    with connect_as_admin(settings, DATABASE) as admin:
        # The generator writes country names such as Côte d'Ivoire in LATIN1, not UTF-8.
        cursor = admin.execute(
            sql.SQL("COPY {} FROM {} WITH (DELIMITER '|', NULL '', ENCODING 'LATIN1')").format(
                sql.Identifier(table), sql.Literal(f"{DATA_FOLDER}/{table}.dat")
            )
        )
        return cursor.rowcount


def finish(settings: DatabaseSettings) -> None:
    with connect_as_admin(settings, DATABASE, autocommit=True) as admin:
        admin.execute("CREATE EXTENSION IF NOT EXISTS pg_stat_statements")
        admin.execute("CREATE EXTENSION IF NOT EXISTS hypopg")
        reader = sql.Identifier(settings.reader_user)
        admin.execute(sql.SQL("GRANT SELECT ON ALL TABLES IN SCHEMA public TO {}").format(reader))
        # The planner needs table statistics to estimate costs.
        admin.execute("VACUUM ANALYZE")


if __name__ == "__main__":
    sys.exit(main())
