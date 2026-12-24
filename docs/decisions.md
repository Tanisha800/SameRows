# Decisions

Each entry: what we chose, what we rejected, and why.

## Phase 1: checker

**1. Test on generated databases.**
Rejected: formal proof tools, and asking an LLM whether two queries are equal. Proof tools support only
part of SQL, and an LLM can be wrong in the same way as the rewrite. Testing gives a concrete failing
example, but it can miss mistakes, so we never say "proven".

**2. Many tiny databases instead of one large one.**
A large random table rarely has the exact NULL, tie or empty table that exposes a mistake. Tiny ones are
fast and make failing examples readable. The cost: mistakes that need many rows can be missed.

**3. Take values from the queries and from CHECK constraints.**
Rejected: purely random values. For `total > 100` we try 99, 100 and 101, because `>` and `>=` differ
only at exactly 100.

**4. Let Postgres enforce constraints.**
Rejected: checking constraints again in Python. We propose a row and skip it if Postgres refuses it, so
there is no second implementation that could disagree.

**5. Compare order using tie groups.**
Rejected: comparing sorted lists exactly, which would reject correct rewrites that swap tied rows. We
run the old query again with its sort keys added, find the groups of tied rows, and compare per group.

**6. Lists of allowed functions and types.**
Rejected: a list of forbidden functions, because anything we forgot would get through. The read-only,
non-superuser role is a second barrier.

**7. CANNOT_CHECK whenever the evidence is weak.**
This covers errors, timeouts, tables that never got rows, and an old query that returned the same result
on every database. In the last case both queries agree, but nothing was tested. If another database
shows a real difference, REJECTED wins.

**8. Unsafe input is CANNOT_CHECK, not REJECTED.**
REJECTED must come with a failing example, and we never run a DELETE to get one.

**9. Column names and types must match.**
Rejected: comparing values only. A renamed column can break the application that reads the result.

**10. LIMIT and OFFSET need a provably unique order and a value below 5.**
Without a unique order, both results can be correct and still differ. With a larger value, tiny tables
never reach the limit: a test showed that removing `LIMIT 100` was reported as NO_DIFFERENCE_FOUND.
Many real queries use LIMIT 100, so Phase 2 needs a better answer than refusing them.

**11. psycopg 3 as the Postgres driver.**
Python needs a driver to talk to Postgres. Rejected: calling `psql` and parsing its text output, which
cannot reliably tell NULL from empty text.

**12. HypoPG waits until Phase 2.**
The checker does not suggest indexes, so the plain `postgres:16` image is enough for now.

## Phase 2, step 1: data and diagnosis

**13. A row limit on every checked query, and going over it is CANNOT_CHECK.**
Phase 1 had a time limit but no row limit, so a large result could fill our memory. Rejected: comparing
only the first rows, because a difference further down would be missed.

**14. DSB without LIMIT 100.**
DSB adds `LIMIT 100` through one setting, which we leave empty. Where the sort order has ties, LIMIT may
keep different rows on each run, so results could not be compared. This changes the benchmark: our timings
are not comparable with published DSB results.

**15. Build DSB's generator with `-fsigned-char`.**
Its C code assumes the type `char` can be negative. That is true on Intel but not on ARM, which Apple
Silicon uses. Rejected: running it under Intel emulation, which is slower.

**16. Load DSB with primary keys only.**
DSB ships a file with 56 extra indexes made for a 100 GB database. Loading them would leave little for our
index suggestions to find.

**17. Save our own record of every run, besides pg_stat_statements.**
pg_stat_statements replaces values with `$1`, and we need the real ones to check and time a query. It also
leaves out queries that were stopped by the time limit, which are the slowest ones. The two are joined on
Postgres's query id.

**18. Run the workload one query at a time.**
Rejected: running queries in parallel, which is faster but makes them slow each other down.

**19. Save the conditions of each run.**
Database size, time limit and the main Postgres settings are stored with every timing, because a timing
means little without them.
