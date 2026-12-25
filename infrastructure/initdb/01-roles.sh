#!/bin/sh
# Runs once, when the database volume is new. The passwords come from the environment.
set -eu
psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d postgres \
  -v owner="$OWNER_PASSWORD" -v app="$APP_PASSWORD" -v worker="$WORKER_PASSWORD" <<'SQL'
CREATE ROLE logistics_owner LOGIN PASSWORD :'owner';
CREATE ROLE logistics_app LOGIN PASSWORD :'app' NOSUPERUSER NOBYPASSRLS;
CREATE ROLE logistics_worker LOGIN PASSWORD :'worker' NOSUPERUSER NOBYPASSRLS;
CREATE DATABASE logistics OWNER logistics_owner;
\connect logistics
GRANT USAGE ON SCHEMA public TO logistics_app;
SQL
