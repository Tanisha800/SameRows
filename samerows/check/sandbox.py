"""Step 4: a temporary database where both queries run.

Two connections are used on purpose:
- the admin connection creates the database and loads generated rows
- the reader connection runs the queries; it is read-only and has a time limit
"""

import uuid
from types import TracebackType

import psycopg
from psycopg import sql

from samerows.models import Database, QueryResult, Row
from samerows.schema_reader import Table
from samerows.settings import DatabaseSettings


class QueryFailed(Exception):
    """A query raised an error or ran out of time."""

    def __init__(self, message: str, will_always_fail: bool) -> None:
        super().__init__(message)
        self.will_always_fail = will_always_fail


class Sandbox:
    """Use with `with`, so the temporary database is always dropped."""

    def __init__(self, settings: DatabaseSettings, schema_sql: str, statement_timeout_ms: int) -> None:
        self._settings = settings
        self._schema_sql = schema_sql
        self._statement_timeout_ms = statement_timeout_ms
        self._database_name = f"samerows_scratch_{uuid.uuid4().hex[:12]}"

    def __enter__(self) -> "Sandbox":
        self._server = self._connect_as_admin("samerows", autocommit=True)
        try:
            name = sql.Identifier(self._database_name)
            self._server.execute(sql.SQL("CREATE DATABASE {}").format(name))
            self._server.execute(sql.SQL("REVOKE TEMPORARY ON DATABASE {} FROM PUBLIC").format(name))
            self.admin = self._connect_as_admin(self._database_name, autocommit=False)
            self._create_tables()
            self._reader = self._connect_as_reader()
        except BaseException:
            self._drop_database()  # __exit__ does not run when __enter__ fails
            raise
        return self

    def __exit__(
        self,
        error_type: type[BaseException] | None,
        error: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self._reader.close()
        self.admin.close()
        self._drop_database()

    def _drop_database(self) -> None:
        name = sql.Identifier(self._database_name)
        self._server.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(name))
        self._server.close()

    def _connect_as_admin(self, database_name: str, autocommit: bool) -> psycopg.Connection:
        return psycopg.connect(
            host=self._settings.host,
            port=self._settings.port,
            dbname=database_name,
            user=self._settings.admin_user,
            password=self._settings.admin_password,
            autocommit=autocommit,
            connect_timeout=5,
            # The data is disposable, so do not wait for the disk on every commit.
            options="-c synchronous_commit=off",
        )

    def _connect_as_reader(self) -> psycopg.Connection:
        connection = psycopg.connect(
            host=self._settings.host,
            port=self._settings.port,
            dbname=self._database_name,
            user=self._settings.reader_user,
            password=self._settings.reader_password,
            connect_timeout=5,
            options=f"-c statement_timeout={self._statement_timeout_ms} -c TimeZone=UTC",
        )
        connection.read_only = True
        return connection

    def _create_tables(self) -> None:
        self.admin.execute(self._schema_sql)
        reader = sql.Identifier(self._settings.reader_user)
        self.admin.execute(sql.SQL("GRANT SELECT ON ALL TABLES IN SCHEMA public TO {}").format(reader))
        self.admin.commit()

    def clear_tables(self, tables: list[Table]) -> None:
        """Empty the tables, given parents first. Children must be emptied before parents."""
        for table in reversed(tables):
            # DELETE is faster than TRUNCATE for a handful of rows.
            self.admin.execute(sql.SQL("DELETE FROM {}").format(sql.Identifier(table.name)))

    def try_insert(self, table: Table, row: Row) -> Row | None:
        """Insert a row and return it as stored, or None if Postgres refuses it."""
        try:
            with self.admin.transaction():  # a savepoint: a refused row undoes only itself
                return self._insert(table, row)
        except (psycopg.IntegrityError, psycopg.DataError):
            return None

    def load_exactly(self, tables: list[Table], database: Database) -> None:
        """Replace all rows. Raises psycopg.IntegrityError if they break a constraint."""
        with self.admin.transaction():
            self.clear_tables(tables)
            for table in tables:
                for row in database[table.name]:
                    self._insert(table, row)
        self.admin.commit()

    def commit(self) -> None:
        self.admin.commit()

    def _insert(self, table: Table, row: Row) -> Row:
        names = [column.name for column in table.columns if not column.is_generated]
        statement = sql.SQL(
            "INSERT INTO {} ({}) OVERRIDING SYSTEM VALUE VALUES ({}) RETURNING {}"
        ).format(
            sql.Identifier(table.name),
            sql.SQL(", ").join(map(sql.Identifier, names)),
            sql.SQL(", ").join(sql.Placeholder() * len(names)),
            sql.SQL(", ").join(sql.Identifier(column.name) for column in table.columns),
        )
        # RETURNING gives the stored values, for example after rounding to numeric(10, 2).
        stored_values = self.admin.execute(statement, [row[name] for name in names]).fetchone()
        assert stored_values is not None
        return {column.name: value for column, value in zip(table.columns, stored_values)}

    def run_query(self, query_sql: str) -> QueryResult:
        """Run one untrusted query as the read-only role."""
        try:
            # prepare=True uses a protocol that accepts a single statement only, so
            # "SELECT 1; DROP TABLE x" fails even if our own validation missed it.
            cursor = self._reader.execute(query_sql, prepare=True)
            description = cursor.description or []
            return QueryResult(
                column_names=tuple(column.name for column in description),
                column_types=tuple(column.type_code for column in description),
                rows=cursor.fetchall(),
            )
        except psycopg.errors.QueryCanceled as error:
            raise QueryFailed("it ran out of time", will_always_fail=False) from error
        except psycopg.Error as error:
            message = str(error).splitlines()[0] if str(error) else type(error).__name__
            # Class 42 means a mistake in the SQL itself, such as an unknown column.
            is_sql_mistake = (error.sqlstate or "").startswith("42")
            raise QueryFailed(message, will_always_fail=is_sql_mistake) from error
        finally:
            if not self._reader.closed:
                self._reader.rollback()
