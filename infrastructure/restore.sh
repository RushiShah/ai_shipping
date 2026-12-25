#!/bin/sh
# REPLACES the database and adds the files back:
#   sh infrastructure/restore.sh backups/db-....dump backups/documents-....tar.gz
set -eu
[ $# -eq 2 ] || { echo "usage: restore.sh <db.dump> <documents.tar.gz>"; exit 1; }
compose="docker compose -f docker-compose.prod.yml --env-file ${ENV_FILE:-infrastructure/production.env}"
$compose stop api worker web
$compose exec -T postgres pg_restore -U postgres --clean --if-exists --single-transaction \
  -d logistics < "$1"
$compose run --rm -T --no-deps api tar -C /srv/var/documents -xzf - < "$2"
$compose up -d
