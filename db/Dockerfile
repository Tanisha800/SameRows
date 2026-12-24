# Postgres 16 plus HypoPG, which lets us ask "would this index help?" without building it.
# pg_stat_statements already ships with the base image.
FROM postgres:16

RUN apt-get update \
    && apt-get install -y --no-install-recommends postgresql-16-hypopg \
    && rm -rf /var/lib/apt/lists/*
