# Deployment guide

## Local development

See the [README](../README.md).

## A single server with Docker

Needs Docker with Compose, ports 80 and 443, and a DNS name pointing at the server.

```bash
cp infrastructure/production.env.example infrastructure/production.env
# fill in: four passwords (openssl rand -hex 24), SITE_ADDRESS=your.domain
docker compose -f docker-compose.prod.yml --env-file infrastructure/production.env up -d --build
```

This starts PostgreSQL, applies the migrations, then starts the API, the worker, the web
application and Caddy, which obtains the certificate. Only Caddy is reachable from outside.

Create the first organization and administrator (demo data cannot be loaded in production):

```bash
read -rs BOOTSTRAP_PASSWORD && export BOOTSTRAP_PASSWORD
docker compose -f docker-compose.prod.yml --env-file infrastructure/production.env \
  exec -e BOOTSTRAP_PASSWORD api python -m app.bootstrap --organization "Acme" --email you@acme.example
```

Sign in; you are asked to change the password.

With `ENV=production` the API refuses to start with a published or short database password or
insecure cookies.

**Update:** pull the new code and run the `up -d --build` line again. Migrations run first.
Take a backup before.

## Settings

| Variable | Meaning |
|---|---|
| `SITE_ADDRESS` | Public name Caddy serves |
| `ASSISTANT_PLANNER`, `ANTHROPIC_API_KEY`, `ASSISTANT_MODEL` | See [AI agent design](AI_AGENT_DESIGN.md) |
| `AUTOMATION_KILL_SWITCH` | Stops the automatic escalation everywhere |
| `METRICS_TOKEN` | 20+ characters turns on `GET /api/v1/metrics` with `Authorization: Bearer` |
| `REQUESTS_PER_MINUTE` | Per signed-in session in each API process (one address: five times this); default 600, 0 off |
| `CLIENT_IP_HEADER` | Header the proxy writes with the visitor's address; the compose file sets `X-Client-IP`. Leave empty unless your own proxy overwrites it |

## Backup and restore

```bash
sh infrastructure/backup.sh
sh infrastructure/restore.sh backups/db-....dump backups/documents-....tar.gz
```

Schedule the backup, copy the files off the server, encrypt them, and practise a restore.
Restore loads the dump into a new database and swaps it in only if it loaded completely, so an
older backup also restores and is then upgraded. The database replaced is kept as
`logistics_previous` until the next restore, so allow disk space for two.

## Watching it

- `/api/v1/health` (process) and `/api/v1/ready` (database). From outside, call them through the
  site address.
- JSON logs on standard output, with a correlation ID on every request.
- Metrics: request counts by method and status class, and time spent. Each API process counts
  its own; without the token the endpoint answers 404.
- Alert when the worker stops: documents stay "Queued" and risk is not rechecked.

## Before real users

This setup has been built and started on one machine with generated passwords; it has **not**
been run on a public server or load tested. Read the gaps in
[Security and privacy](SECURITY_AND_PRIVACY.md): above all, connect a real malware scanner,
decide retention, and encrypt the server's disk.
