# System architecture

## How it fits together

A person uses the web application in a browser. The web server forwards everything under
`/api` to the API, so the browser only talks to one address. The API checks who the person is,
which organization they are working in and what they may do, then reads or writes PostgreSQL.
The database checks the organization again.

```
Browser ── Next.js ── /api/* ──> FastAPI ──> PostgreSQL (row-level security)
                                    │              ▲
                                    ▼              │ job queue
                               file storage <── worker (reads documents)
```

In production Caddy sits in front of Next.js and provides HTTPS
(see the [deployment guide](DEPLOYMENT_GUIDE.md)).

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
| `documents` | Upload, the reading worker, review, cross-checks, document sets |
| `carriers`, `pricing`, `performance` | Rate cards, expected price, performance and comparison |
| `risk` | Delay-risk rules and the scheduled sweep |
| `invoices` | Freight invoice checks and two-person decisions |
| `assistant` | Planner, read-only tools, conversations and traces |
| `operations` | Exceptions, detection, approved actions, escalation policy |
| `compliance`, `reports`, `knowledge` | Paperwork checks, exports, procedure search |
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

## Documents

A document set holds the files for one consignment and may be linked to one shipment. Upload
stores the file and queues a job in the same transaction. The worker claims a job with
`FOR UPDATE SKIP LOCKED`, takes on that organization, and saves what was read. It tries three
times, and takes back a job locked for over five minutes. Rows are locked set, then document,
then job.

What was read (`document_extractions`) is never edited. People edit a copy, and each change is
recorded. Differences between documents are computed when asked for, not stored.

Storage, malware scanning and extraction sit behind small functions in `documents/files.py`
and `documents/extraction.py`; the current ones are local or simulated. See
[ADR 0004](ADR/0004-postgres-job-queue.md).

## Web (`apps/web/src`)

Pages under `app/(app)` require a signed-in session. `lib/api.ts` is the only place that calls
the API. Types in `lib/schema.d.ts` are generated from the API.
