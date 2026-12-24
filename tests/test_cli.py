from pathlib import Path

import pytest

from samerows.cli import main


@pytest.mark.parametrize(
    ("new_sql", "expected_code", "expected_label"),
    [
        ("SELECT id FROM customers WHERE city IS NOT NULL", 1, "REJECTED"),
        ("SELECT c.id FROM customers c", 0, "NO_DIFFERENCE_FOUND"),
        ("DROP TABLE customers", 3, "CANNOT_CHECK"),
    ],
)
def test_label_and_exit_code(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    new_sql: str,
    expected_code: int,
    expected_label: str,
) -> None:
    old_file, new_file = tmp_path / "old.sql", tmp_path / "new.sql"
    old_file.write_text("SELECT id FROM customers")
    new_file.write_text(new_sql)

    exit_code = main(["check", str(old_file), str(new_file), "--databases", "20"])

    output = capsys.readouterr().out
    assert exit_code == expected_code
    assert output.startswith(expected_label)
    assert "proven" not in output and "guaranteed" not in output


def test_missing_file_is_a_usage_error(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as stopped:
        main(["check", str(tmp_path / "none.sql"), str(tmp_path / "none.sql")])
    assert stopped.value.code == 2
