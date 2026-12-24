-- SameRows' own tables, in the "samerows" database. The data being queried lives in another one.
-- Safe to run again: existing tables are kept.

CREATE TABLE IF NOT EXISTS queries (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    database_name  text NOT NULL,
    name           text NOT NULL,
    sql_text       text NOT NULL,   -- with its real values; pg_stat_statements replaces them with $1
    fingerprint    bigint NOT NULL, -- Postgres's query id: equal for queries that differ only in values
    -- An edited query becomes a new row, so old timings stay attached to the old text.
    -- The hash is there because an index cannot hold very long text.
    sql_hash       text NOT NULL GENERATED ALWAYS AS (md5(sql_text)) STORED,
    UNIQUE (database_name, name, sql_hash)
);

CREATE INDEX IF NOT EXISTS queries_fingerprint_index ON queries (database_name, fingerprint);

CREATE TABLE IF NOT EXISTS plans (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    query_id        bigint NOT NULL REFERENCES queries (id) ON DELETE CASCADE,
    plan            jsonb NOT NULL,
    estimated_cost  double precision NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS plans_query_index ON plans (query_id, id DESC);

CREATE TABLE IF NOT EXISTS runs (
    id                   bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    query_id             bigint NOT NULL REFERENCES queries (id) ON DELETE CASCADE,
    status               text NOT NULL CHECK (status IN ('finished', 'timeout', 'too_many_rows', 'error')),
    duration_ms          double precision NOT NULL, -- for a timeout: the query took at least this long
    row_count            bigint,
    error_message        text,
    timeout_ms           integer NOT NULL,
    database_size_bytes  bigint NOT NULL,
    postgres_settings    jsonb NOT NULL,
    created_at           timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS runs_query_index ON runs (query_id, id DESC);
