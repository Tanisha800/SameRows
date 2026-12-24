# SameRows

**Faster Postgres queries. Same rows.**

SameRows will find slow Postgres queries, propose rewrites and indexes, reject any rewrite it catches
changing the results, and measure the speedup on a copy of the database.

> Status: Phase 1. Only the **checker** exists. Speedups: not measured yet.

LLM rewrites often look right but return different rows. Tools and papers for LLM query rewriting
already exist, and so does SQL-RewriteBench (arXiv 2607.09251), a public benchmark that checks whether
results match. This project asks a narrower question: how often does the checker itself miss a wrong
rewrite? We measure that with planted mistakes.

## Setup
You need Docker and [uv](https://docs.astral.sh/uv/), which installs Python 3.12.

```bash
make env     # create .env (if you already have one, copy the lines from .env.example)
make up      # start Postgres 16 on 127.0.0.1:5433
uv sync      # install Python packages
```

## Check a rewrite
```bash
uv run samerows check old.sql new.sql --schema my_schema.sql
```
Without `--schema`, it uses `db/sample_schema.sql`. The schema file runs with admin rights in the local
container, so only use one you trust. The two query files are treated as untrusted.

| Label | Meaning | Exit code |
|---|---|---|
| `REJECTED` | The results differ. Includes a small failing example. | 1 |
| `NO_DIFFERENCE_FOUND` | Same results on every generated database. **This is not a proof.** | 0 |
| `CANNOT_CHECK` | No trustworthy answer, for example `random()`, an error or a timeout. | 3 |

## How it works
1. Accept one read-only SELECT that uses known-safe functions.
2. Refuse queries whose result can change by itself, such as `LIMIT` without a unique order.
3. Generate 200 tiny databases with NULLs, duplicates, ties, empty tables and boundary values.
4. Run both queries as a read-only role with a time limit.
5. Compare rows as multisets, and compare order only if the old query has a top-level `ORDER BY`.
6. Remove rows from a failing database while the difference remains.

The reasons behind these choices are in [docs/decisions.md](docs/decisions.md).

## Test it
```bash
make test    # all tests
make pairs   # wrong rewrites caught, correct ones rejected, pairs not checked
```
`make pairs` prints the current score. The checker was developed with the pairs in `planted/` and
`equivalent/`, so that score is optimistic. `benchmarks/pairs/manual/` is for pairs it was not tuned to.

## Known limits
- A mistake that needs more than 5 rows in one table, or an unusual value, can be missed.
- LIMIT or OFFSET of 5 or more is `CANNOT_CHECK`, because the tables are too small to test it.
- Supported column types: integers, numeric, text, boolean, date and timestamp.
- Not supported yet: floats, recursive queries, `string_agg`/`array_agg`, views, custom functions,
  and tables with circular foreign keys. These give `CANNOT_CHECK`.
