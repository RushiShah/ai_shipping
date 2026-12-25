# AI Shipping & Logistics Intelligence Platform

A multi-tenant logistics operations platform. The full product is described in
[requirements.md](requirements.md) and is built in releases.

**What it does:** organizations, roles and projects with an audit log; carriers, rate cards and
performance; shipments with a timeline, simulated tracking and delay-risk warnings; a control
tower; commercial invoices and packing lists; freight invoice checking; an AI command center that
answers from your records; exceptions with approved actions; compliance checks; reports (CSV,
Excel, PDF); searchable procedures; and one opt-in automation.

**What is simulated or not built:** no real carrier, tracking, email, OCR or malware-scanning
service is connected. The assistant uses fixed rules unless you give it an Anthropic key. Other
document types (bill of lading, air waybill, label, proof of delivery, purchase order) are not
read, risk is rules rather than a trained model, and warehouse visibility is left out.

No external API keys are needed. To deploy, see the [deployment guide](docs/DEPLOYMENT_GUIDE.md).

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

Documents are read by a second process. Without it, uploads stay "Queued". In another
terminal:

```bash
cd apps/api
uv run python -m app.documents.worker
```

`uv run python -m app.devserver` starts the API and the worker together, without auto-reload.

In a second terminal:

```bash
cd apps/web
pnpm install
pnpm dev                             # http://localhost:3000
```

### If your database was created before documents were added

The worker signs in to the database with its own restricted role. A new database gets it
automatically. Add it to an existing one once, without losing data, then migrate:

```bash
docker compose exec postgres psql -U postgres -c "CREATE ROLE logistics_worker LOGIN PASSWORD 'worker_dev' NOSUPERUSER NOBYPASSRLS"
cd apps/api && uv run alembic upgrade head && uv run python -m app.demo.seed
```

## Trying documents

Reading is **simulated**: it only understands the files in [samples/documents](samples/documents/).
Upload `matching-invoice.pdf` with `matching-packing-list.pdf` for the straight path, or the
`differences-` pair to see disagreements. Any other PDF or image fails to read and can be
entered by hand. Uploaded files are kept in `var/documents` (`DOCUMENT_STORAGE_DIR`).

## Delay risk

All tracking is **simulated**. Fixed rules (not a trained model) add points for a missed step
of the carrier's timeline, a hold or exception, silence, a pickup that is nearly due, a long
wait, and a carrier's poor record. 30 points is Medium, 60 is High; Medium or High counts as
"At risk" unless the shipment is already delayed. A warning is not a carrier commitment.

A shipment the carrier holds counts as quiet after 24 h (parcel, air), 48 h (road) or 120 h
(ocean). An organization administrator can change these. Each change is checked at once; the
background worker rechecks every organization every 15 minutes, so **the worker must be
running** (`python -m app.devserver` starts it).

An existing database needs `cd apps/api && uv run alembic upgrade head`. Shipments are then
checked by the first sweep. The demo's quiet and stuck shipments appear after "Reset demo data".

## Carrier rates, performance and comparison

**Rate cards** belong to one carrier service and one route (origin country to destination
country) for a period. Add them on the carrier's page or by CSV. Once a card has priced a
shipment, only its end date can change; deactivate a service or carrier you cannot delete.

**Expected price:** chargeable weight is the greater of actual weight and volume weight
(length × width × height in cm ÷ the card's divisor; 5000 parcel and air, 3000 road, 1000
ocean). The whole weight is charged at its band's rate, raised to the minimum charge, then
each "always" surcharge is added. A shipment is priced with the card valid on its planned
pickup date and repriced on changes until it is picked up; "Recalculate" does it on request.
Entered quoted, estimated and actual costs are never changed.

**Performance** counts shipments picked up in the period (default: the last 12 months):
on-time and average transit over deliveries; delay rate (ever marked delayed, or delivered
late) and exception rate (ever exception, damaged or lost) over all of them; average actual
cost per currency. Under 10 shipments reads "Not enough data". A carrier is flagged on a route
when its on-time rate is 10 points or more below all carriers together.

**Comparison** follows one priority (cost, speed or reliability; the organization sets the
default). It only advises, and never converts currencies.

Demo rates are **invented** and labelled "Demo rates". An existing database needs
`cd apps/api && uv run alembic upgrade head`, then "Reset demo data" on the Control Tower.

## Freight invoices

Upload a carrier's invoice under **Freight invoices**, check the figures read from it and
confirm. The system matches each billed shipment (tracking number, then our reference),
compares the bill with the shipment's saved expected price and flags what differs: amounts and
surcharges above what was agreed, weight more than 1% over, repeated or already-billed
charges, a duplicate invoice, a total that does not add up, and what it cannot check (no saved
price, or a different currency: nothing is converted). Lower charges and tax are not flagged.

Mark each flag valid, invalid or needing information, then recommend approval or dispute.
**A second person** decides: whoever corrected, confirmed, matched, judged or recommended
cannot. Approval records the billed amount, without tax, as the shipment's actual cost; a
figure a person entered is never overwritten. A disputed invoice gives a summary to send the
carrier; nothing is paid or sent by the system.

| Role | May |
|---|---|
| Organization Administrator | everything, including deciding |
| Finance / Accounts | upload, correct, judge, recommend |
| Operations Manager | view |

Only members with access to all projects see invoices. Amounts within the tolerance (1.00 in
the invoice's currency, set on the Organization page) are not flagged.

Reading is **simulated**: upload `freight-invoice-clean.pdf` for an invoice that agrees, or
`freight-invoice-problems.pdf` for one that does not, from
[samples/documents](samples/documents/). An existing database needs
`cd apps/api && uv run alembic upgrade head`, then "Reset demo data", which also seeds four
invoices in different states.

## Asking, approving and reporting

See [demo scenarios](docs/DEMO_SCENARIOS.md) 10 to 13. An existing database needs
`cd apps/api && uv run alembic upgrade head`, then "Reset demo data".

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

`docker compose down -v` deletes the local database. Delete `var/documents` to remove the
uploaded files.

## Documentation

[Architecture](docs/SYSTEM_ARCHITECTURE.md) · [Database](docs/DATABASE_DESIGN.md) ·
[API](docs/API_SPECIFICATION.md) · [Demo walkthrough](docs/DEMO_SCENARIOS.md) ·
[Security and privacy](docs/SECURITY_AND_PRIVACY.md) · [Testing](docs/TESTING_STRATEGY.md) ·
[AI agents](docs/AI_AGENT_DESIGN.md) · [AI guardrails](docs/AI_GUARDRAILS.md) ·
[Integrations](docs/INTEGRATION_DESIGN.md) · [Deployment](docs/DEPLOYMENT_GUIDE.md) ·
[Decisions](docs/ADR/)
