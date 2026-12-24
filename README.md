# AI Shipping & Logistics Intelligence Platform

A multi-tenant logistics operations platform. The full product is described in
[requirements.md](requirements.md) and is built in releases.

**What works today (release 1):** sign-in, multiple organizations, roles and permissions,
projects and an audit log; carriers; shipments with a controlled lifecycle and timeline; a
tracking simulator; the Control Tower dashboard with map and drill-down; CSV import and export.

**Not built yet:** documents, delay-risk prediction, rate cards and freight invoices,
exceptions, the AI Command Center and approvals.

No external API keys are needed. All data is local demo data.

## Requirements

Docker, Python 3.13 with [uv](https://docs.astral.sh/uv/), Node 24 with pnpm.

## Run it

```bash
docker compose up -d --wait          # PostgreSQL on port 5433

cd apps/api
uv sync
uv run alembic upgrade head          # create the tables
uv run python -m app.demo.seed       # demo organizations, users, carriers, 500 shipments
uv run uvicorn app.main:app --reload # API on port 8000
```

In a second terminal:

```bash
cd apps/web
pnpm install
pnpm dev                             # http://localhost:3000
```

## Demo sign-ins

Password for all of them: `DemoPass!2026` (change it with `DEMO_PASSWORD` before seeding).

| Email | Role |
|---|---|
| org_admin@northwind.example | Organization Administrator |
| ops_manager@northwind.example | Operations Manager |
| operator@northwind.example | Shipment Operator |
| finance@northwind.example | Finance / Accounts |
| compliance@northwind.example | Compliance |
| viewer@northwind.example | Analyst / Viewer |
| admin@contoso.example | Administrator of a second organization |

## Test

```bash
cd apps/api && uv run pytest && uv run ruff check . && uv run mypy app
cd apps/web && pnpm test && pnpm typecheck && pnpm lint
cd apps/web && pnpm e2e              # first: pnpm exec playwright install chromium
```

The API tests and `pnpm e2e` use the `logistics_test` database and **erase it**. Do not run
them at the same time.

After changing API shapes, regenerate the web types:

```bash
cd apps/api && uv run python -c "import json; from app.main import app; print(json.dumps(app.openapi()))" > ../web/openapi.json
cd ../web && pnpm gen:api
```

## Start over

`docker compose down -v` deletes the local database.

## Documentation

[Architecture](docs/SYSTEM_ARCHITECTURE.md) · [Database](docs/DATABASE_DESIGN.md) ·
[API](docs/API_SPECIFICATION.md) · [Demo walkthrough](docs/DEMO_SCENARIOS.md) ·
[Security and privacy](docs/SECURITY_AND_PRIVACY.md) · [Testing](docs/TESTING_STRATEGY.md) ·
[Decisions](docs/ADR/)
