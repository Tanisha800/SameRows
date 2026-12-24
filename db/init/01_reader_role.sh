#!/bin/bash
# Runs once, when the database volume is first created.
# Untrusted queries log in as this role: not a superuser, and read-only by default.
set -euo pipefail

psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -v reader="$SAMEROWS_READER_USER" -v password="$SAMEROWS_READER_PASSWORD" <<'SQL'
CREATE ROLE :"reader" LOGIN PASSWORD :'password'
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION;
ALTER ROLE :"reader" SET default_transaction_read_only = on;
SQL
