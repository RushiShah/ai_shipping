#!/bin/sh
# Puts a backup in place of the database and adds the files back:
#   sh infrastructure/restore.sh backups/db-....dump backups/documents-....tar.gz
# The dump goes into a new database, which is swapped in only if it loaded completely, so a
# backup older than the application also restores. The database replaced is kept as
# logistics_previous until the next restore.
set -eu
[ $# -eq 2 ] || { echo "usage: restore.sh <db.dump> <documents.tar.gz>"; exit 1; }
compose="docker compose -f docker-compose.prod.yml --env-file ${ENV_FILE:-infrastructure/production.env}"
psql="$compose exec -T postgres psql -U postgres -d postgres -v ON_ERROR_STOP=1 -q -o /dev/null"
$compose stop api worker web
$psql -c "DROP DATABASE IF EXISTS logistics_restore WITH (FORCE)" \
  -c "CREATE DATABASE logistics_restore OWNER logistics_owner"
$compose exec -T postgres pg_restore -U postgres --single-transaction -d logistics_restore < "$1"
$psql -c "DROP DATABASE IF EXISTS logistics_previous WITH (FORCE)" \
  -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = 'logistics'" \
  -c "ALTER DATABASE logistics RENAME TO logistics_previous" \
  -c "ALTER DATABASE logistics_restore RENAME TO logistics"
$compose run --rm -T --no-deps api tar -C /srv/var/documents -xzf - < "$2"
$compose up -d
