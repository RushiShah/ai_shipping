# System architecture

## How it fits together

A person uses the web application in a browser. The web server forwards everything under
`/api` to the API, so the browser only talks to one address. The API checks who the person is,
which organization they are working in and what they may do, then reads or writes PostgreSQL.
The database checks the organization again.

```
Browser ── Next.js ── /api/* ──> FastAPI ──> PostgreSQL (row-level security)
```

## API (`apps/api/app`)

| Module | Responsibility |
|---|---|
| `identity` | Sign-in, sessions, organizations, users, roles, projects |
| `audit` | Append-only record of changes |
| `carriers` | Carriers and their services |
| `shipments` | Shipment records, lifecycle rules, scope and filters |
| `tracking` | The one ingestion path for events, whatever their source |
| `dashboard` | Control Tower figures |
| `importexport` | CSV import and export |
| `demo` | Seed data, simulator and reset for demo organizations |
| `db`, `errors`, `logging`, `pagination`, `config` | Shared plumbing |

A module has a `router` (HTTP), `service` (rules and transactions), `repository` (queries),
`models` and `schemas`. Modules use each other through services.

## A request

1. `current_session` reads the cookie and, for writes, checks the CSRF token.
2. `current_context` sets the organization on the database session and loads the person's
   role. Permissions are read on every request, so changes apply immediately.
3. `require("module:action")` refuses callers without the permission.
4. The service makes the change and its audit row in one transaction.

Errors are always `{"error": {"code", "message"}}`. Every response carries
`X-Correlation-ID`, which also appears in the JSON logs and audit rows.

## Shipments

Every shipment query starts from `shipments.repository.visible`, which applies organization,
project scope and soft deletion. The list, dashboard and export share `apply_filters`, so
their numbers agree.

Status changes only happen through `tracking.service.ingest`. An event changes the status if
the lifecycle allows the move and no newer event has already set it; otherwise it is kept on
the timeline only. A person's manual change is checked against the lifecycle and then applied.
Future carrier adapters translate their events into `tracking.schemas.EventIn`.

## Web (`apps/web/src`)

Pages under `app/(app)` require a signed-in session. `lib/api.ts` is the only place that calls
the API. Types in `lib/schema.d.ts` are generated from the API.
