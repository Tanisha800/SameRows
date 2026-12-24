"""Scores the checker on the query pairs. Run with: make pairs

The folder says what each pair is (planted or equivalent). The checker never sees that.
"""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from samerows.check.checker import check_queries
from samerows.check.models import CheckResult, Label

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PAIRS_FOLDER = PROJECT_ROOT / "benchmarks" / "pairs"
SCHEMA_FILE = PROJECT_ROOT / "db" / "sample_schema.sql"

# Few enough for an 8 GB Mac. More would slow queries down and could cause timeouts.
PARALLEL_CHECKS = 4


def list_pairs(folder: Path) -> list[Path]:
    return sorted(old_file.parent for old_file in folder.glob("*/old.sql"))


def check_pair(folder: Path) -> CheckResult:
    return check_queries(
        (folder / "old.sql").read_text(), (folder / "new.sql").read_text(), SCHEMA_FILE.read_text()
    )


def report_group(title: str, planted: list[Path], equivalent: list[Path]) -> None:
    print(f"\n{title}")
    if not planted and not equivalent:
        print("  no pairs yet")
        return

    with ThreadPoolExecutor(max_workers=PARALLEL_CHECKS) as pool:
        results = list(pool.map(check_pair, planted + equivalent))
    for folder, result in zip(planted + equivalent, results):
        print(f"  {folder.parent.name + '/' + folder.name:<44} {result.label:<20} {result.reason}")

    planted_labels = [result.label for result in results[: len(planted)]]
    equivalent_labels = [result.label for result in results[len(planted) :]]
    not_checked = (planted_labels + equivalent_labels).count(Label.CANNOT_CHECK)
    print()
    print(f"  Wrong rewrites caught:             {planted_labels.count(Label.REJECTED)} of {len(planted)}")
    print(f"  Wrong rewrites missed:             {planted_labels.count(Label.NO_DIFFERENCE_FOUND)} of {len(planted)}")
    print(f"  Correct rewrites wrongly rejected: {equivalent_labels.count(Label.REJECTED)} of {len(equivalent)}")
    print(f"  Pairs it could not check:          {not_checked} of {len(results)}")


def main() -> None:
    report_group(
        "Development pairs (the checker was built with these)",
        list_pairs(PAIRS_FOLDER / "planted"),
        list_pairs(PAIRS_FOLDER / "equivalent"),
    )
    report_group(
        "Manual pairs (never used for tuning)",
        list_pairs(PAIRS_FOLDER / "manual" / "planted"),
        list_pairs(PAIRS_FOLDER / "manual" / "equivalent"),
    )


if __name__ == "__main__":
    main()
