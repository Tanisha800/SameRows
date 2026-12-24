"""Reads database connection settings from the environment or from .env."""

import os
from dataclasses import dataclass
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


class MissingSetting(Exception):
    """A required setting is neither in the environment nor in .env."""


@dataclass(frozen=True)
class DatabaseSettings:
    host: str
    port: int
    admin_user: str
    admin_password: str
    reader_user: str
    reader_password: str


def load_database_settings() -> DatabaseSettings:
    values = read_env_file(ENV_FILE) | dict(os.environ)  # real environment variables win

    def require(name: str) -> str:
        if not values.get(name):
            raise MissingSetting(f"{name} is not set. See .env.example.")
        return values[name]

    return DatabaseSettings(
        host=require("SAMEROWS_DB_HOST"),
        port=int(require("SAMEROWS_DB_PORT")),
        admin_user=require("SAMEROWS_ADMIN_USER"),
        admin_password=require("SAMEROWS_ADMIN_PASSWORD"),
        reader_user=require("SAMEROWS_READER_USER"),
        reader_password=require("SAMEROWS_READER_PASSWORD"),
    )


def read_env_file(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    values: dict[str, str] = {}
    for line in path.read_text().splitlines():
        name, separator, value = line.partition("=")
        if separator and not name.strip().startswith("#"):
            values[name.strip()] = value.strip()
    return values
