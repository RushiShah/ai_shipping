#!/bin/sh
# Database and uploaded files into ./backups. Run from the repository root.
set -eu
compose="docker compose -f docker-compose.prod.yml --env-file ${ENV_FILE:-infrastructure/production.env}"
stamp=$(date -u +%Y%m%d-%H%M%S)
mkdir -p backups
$compose exec -T postgres pg_dump -U postgres --format=custom logistics > "backups/db-$stamp.dump"
$compose exec -T api tar -C /srv/var/documents -czf - . > "backups/documents-$stamp.tar.gz"
echo "backups/db-$stamp.dump"
echo "backups/documents-$stamp.tar.gz"
