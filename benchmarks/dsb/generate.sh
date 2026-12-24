#!/bin/bash
# Runs inside the generator container.
#   generate.sh data      writes the table files to /data
#   generate.sh queries   writes the SQL queries to /queries
set -euo pipefail

SCALE_GB=1
SEED=997
INSTANCES_PER_TEMPLATE=2

cd /dsb/code/tools

generate_data() {
  # All tables are made in one run: DSB links values across tables.
  ./dsdgen -scale "$SCALE_GB" -dir /data -terminate n -force -rngseed "$SEED"
  cp /dsb/scripts/create_tables.sql /data/create_tables.sql
}

generate_queries() {
  # DSB adds LIMIT 100 through this one setting. Without a unique sort order, LIMIT may
  # keep different tied rows on each run, so results could not be compared. We leave it out.
  sed -i 's/^define __LIMITC = .*/define __LIMITC = "";/' /dsb/query_templates_pg/*/postgres.tpl

  local template folder name
  for template in /dsb/query_templates_pg/*/query*.tpl; do
    folder="$(dirname "$template")"
    name="$(basename "$folder")_$(basename "$template" .tpl)"
    mkdir -p /tmp/one_template
    ./dsqgen -output_dir /tmp/one_template -streams "$INSTANCES_PER_TEMPLATE" \
      -directory "$folder" -template "$(basename "$template")" \
      -dialect postgres -rngseed "$SEED" -scale "$SCALE_GB" >/dev/null
    for ((number = 0; number < INSTANCES_PER_TEMPLATE; number++)); do
      mv "/tmp/one_template/query_${number}.sql" "/queries/${name}_${number}.sql"
    done
  done
}

case "${1:-}" in
  data) generate_data ;;
  queries) generate_queries ;;
  *) echo "usage: generate.sh data|queries"; exit 64 ;;
esac
