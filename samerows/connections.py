"""Opens database connections. Queries from outside always go through connect_as_reader."""

import psycopg

from samerows.settings import DatabaseSettings

CONNECT_TIMEOUT_SECONDS = 5


def connect_as_admin(
    settings: DatabaseSettings, database_name: str, autocommit: bool = False
) -> psycopg.Connection:
    return psycopg.connect(
        host=settings.host,
        port=settings.port,
        dbname=database_name,
        user=settings.admin_user,
        password=settings.admin_password,
        autocommit=autocommit,
        connect_timeout=CONNECT_TIMEOUT_SECONDS,
    )


def connect_as_reader(
    settings: DatabaseSettings, database_name: str, statement_timeout_ms: int
) -> psycopg.Connection:
    connection = psycopg.connect(
        host=settings.host,
        port=settings.port,
        dbname=database_name,
        user=settings.reader_user,
        password=settings.reader_password,
        connect_timeout=CONNECT_TIMEOUT_SECONDS,
        options=f"-c statement_timeout={statement_timeout_ms} -c TimeZone=UTC",
    )
    connection.read_only = True
    return connection
