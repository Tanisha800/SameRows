from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session")
def schema_sql() -> str:
    return (PROJECT_ROOT / "db" / "sample_schema.sql").read_text()
