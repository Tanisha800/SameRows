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
