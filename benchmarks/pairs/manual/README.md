# Manual pairs

Pairs written by a person, kept separate from the ones the checker was developed with.
**The checker is never tuned to these**, so they are the fairer test of it.

Add one folder per pair, using the tables in `db/sample_schema.sql`:

```text
manual/planted/<name>/old.sql       new.sql returns different rows
manual/planted/<name>/new.sql
manual/equivalent/<name>/old.sql    new.sql always returns the same rows
manual/equivalent/<name>/new.sql
```

`make pairs` picks them up and reports them separately. The unit tests do not run them.
