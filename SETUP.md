# Setup Guide

How to install and run the AI Shipping & Logistics Intelligence Platform on your own computer.
No API keys are needed: tracking, email and document reading are simulated.

## 1. Install these first

| Tool | Version | Check with |
|---|---|---|
| [Git](https://git-scm.com/) | any recent | `git --version` |
| [Docker Desktop](https://www.docker.com/products/docker-desktop/) (includes Compose) | any recent | `docker --version` |
| [Python](https://www.python.org/) | 3.13 or newer | `python --version` |
| [uv](https://docs.astral.sh/uv/) | any recent | `uv --version` |
| [Node.js](https://nodejs.org/) | 24 | `node --version` |
| pnpm | 10 | `pnpm --version` |

If `pnpm` is missing, run `npm install -g pnpm@10`.

The commands below work in PowerShell, macOS Terminal and Linux shells.

## 2. Get the code

```bash
git clone https://github.com/RushiShah/ai_shipping.git
cd ai_shipping
```

## 3. First-time setup

Start Docker Desktop, then run these from the project folder.

```bash
docker compose up -d --wait
```

This starts the database (PostgreSQL) on port 5433.

```bash
cd apps/api
uv sync
uv run alembic upgrade head
uv run python -m app.demo.seed
cd ../web
pnpm install
cd ../..
```

This creates the tables, loads the demo data (organizations, users, carriers, 500 shipments) and
installs the web app.

## 4. Run the application

Make sure Docker Desktop is running, then start the database:

```bash
docker compose up -d --wait
```

**Terminal 1: API and background worker (port 8000)**

```bash
cd apps/api
uv run python -m app.devserver
```

**Terminal 2: web app (port 3000)**

```bash
cd apps/web
pnpm dev
```

Open **http://localhost:3000**. The first visit to each page can take a few seconds.

To stop, press `Ctrl+C` in both terminals, then run `docker compose stop` if you also want to
stop the database. Your data is kept.

## 5. Demo sign-ins

**Password for every account:** `DemoPass!2026`

| Email | Role |
|---|---|
| `org_admin@northwind.example` | Organization Administrator (sees everything) |
| `ops_manager@northwind.example` | Operations Manager |
| `operator@northwind.example` | Shipment Operator |
| `finance@northwind.example` | Finance / Accounts |
| `compliance@northwind.example` | Compliance |
| `viewer@northwind.example` | Analyst / Viewer |
| `admin@contoso.example` | Administrator of a second organization |

Some actions need two people. For example, sign in as `operator` to ask for an action, then as
`ops_manager` to approve it.

> These accounts are for local use and demos only. The password is public. Before loading demo
> data on a server that others can reach, set your own `DEMO_PASSWORD`.

## 6. Things to try

- **Control Tower:** press **Simulate tracking events** to move shipments along, or **Reset demo
  data** to start the demo again.
- **Documents:** upload `matching-invoice.pdf` with `matching-packing-list.pdf` from
  `samples/documents`. Use the `differences-` pair to see disagreements. Only the sample files
  can be read; other files are entered by hand.
- **Freight invoices:** upload `freight-invoice-clean.pdf` or `freight-invoice-problems.pdf`
  from `samples/documents`.
- **AI Command Center:** ask "Show delayed shipments" or "Weekly operations report".

More walkthroughs are in [docs/DEMO_SCENARIOS.md](docs/DEMO_SCENARIOS.md).

## 7. Settings (optional)

The defaults work without any settings file. To change them, copy `.env.example` to
`apps/api/.env` and edit it.

## 8. If something goes wrong

| Problem | What to do |
|---|---|
| `docker compose` cannot connect | Start Docker Desktop and wait until it says it is running. |
| Port 3000, 8000 or 5433 is already in use | Close the other program using that port, then start again. |
| The web page opens but sign-in fails | Check that Terminal 1 (the API) is running and that you ran the demo seed. |
| An uploaded document stays "Queued" | The worker is not running. Start the API with `uv run python -m app.devserver`. |
| Errors about missing tables or columns | Run `uv run alembic upgrade head` in `apps/api`. |

**Start completely fresh:** `docker compose down -v` **permanently deletes the local database**,
including anything you entered. Then repeat section 3. Uploaded files are kept in
`var/documents`; delete that folder to remove them too.

## 9. Run the tests

```bash
cd apps/api
uv run pytest
uv run ruff check .
uv run mypy app
```

```bash
cd apps/web
pnpm test
pnpm typecheck
pnpm lint
pnpm exec playwright install chromium   # first time only
pnpm e2e
```

The API tests and `pnpm e2e` **erase the `logistics_test` database**. Do not run them at the same
time.

## 10. Deploying to a server

See [docs/DEPLOYMENT_GUIDE.md](docs/DEPLOYMENT_GUIDE.md).
