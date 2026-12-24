# Design: Foundation and Core Logistics (Release 1)

Date: 2026-12-24
Source: `requirements.md` (PRD v1.0), Phases 0 and 1
Status: awaiting approval

## 1. Intent

Build the base of a real logistics product, not a throwaway demo. Release 1 lets a logistics
team sign in to their organization, manage shipments through a controlled lifecycle, follow
each shipment's timeline, and see operational health on a Control Tower dashboard. All data is
seeded, simulated, imported or typed in by users.

Later releases (documents, tracking intelligence, carrier and cost intelligence, AI Command
Center, approvals) build on it, so tenant isolation, permissions, audit and tests come first.

## 2. Goals, non-goals, anti-goals

**Goals**

- Sign-in, organizations, projects, roles and permissions enforced in the backend.
- Append-only audit trail for every change.
- Shipment management: parties, addresses, items, packages, status history, notes, costs.
- Carrier and carrier service management.
- Shipment event timeline fed by manual actions and a simulator.
- Control Tower dashboard with filters and drill-down.
- Search, filters, pagination, CSV import and export.
- Repeatable demo data with reset.

**Non-goals for this release**

Documents and OCR, delay-risk prediction, stale-tracking detection, rate cards, freight
invoices, AI or LLM features, exceptions, approval workflows, document attachments, MFA, SSO,
platform administrator console, cloud deployment, Redis and background workers.

Dashboard widgets that depend on these (AI summary, exceptions, approvals) are left out
rather than shown with fake numbers.

**Anti-goals** (failure even if it "works")

- One organization can ever see or change another's data.
- A permission is enforced only by hiding a button.
- Dashboard numbers that do not match the records behind them.
- Simulated data that looks live.

## 3. Constraints

- No real API keys. Anything that would need one gets a mock behind an interface. Release 1
  needs no external keys at all.
- Developed on Windows 11 with Python 3.13, Node 24, pnpm, Docker.
- Modular monolith.

## 4. Approaches considered

| Approach | Trade-off | Outcome |
|---|---|---|
| PRD phase order: foundation, then core logistics | Solid base; AI arrives late | **Chosen by product owner** |
| Delayed-shipment vertical slice | Shows AI early; thinner base | Rejected |
| Documents-to-shipment slice | Visual demo; relies on mock extraction | Rejected |

## 5. Architecture

```
Browser ── Next.js (web) ──/api/* proxy──> FastAPI (api) ──> PostgreSQL
                                             │
                                   simulator (CLI + admin action)
```

- **Repository:** `apps/api` (FastAPI, SQLAlchemy 2, Alembic, Pydantic, managed with `uv`),
  `apps/web` (Next.js, TypeScript, Tailwind, shadcn/ui, pnpm), `docs/`, `docker-compose.yml`.
- **API modules:** `identity` (auth, orgs, users, roles), `audit`, `carriers`, `shipments`,
  `tracking` (events and ingestion), `dashboard`, `importexport`, `demo` (seed, simulator).
  Each has router, service, repository, models, schemas. Modules call each other through
  services only.
- **Database:** PostgreSQL in Docker on host port 5433 (to avoid a local install on 5432).
  PostGIS and pgvector are added when a feature needs them.
- **API types:** the web app's types are generated from the API's OpenAPI schema.

## 6. Identity, tenancy, permissions

- A user can belong to several organizations and picks one after sign-in.
- **Sessions:** server-side sessions stored in PostgreSQL, opaque token in an httpOnly,
  SameSite=Lax cookie (Secure outside local). Passwords hashed with Argon2id. Mutating
  requests require a CSRF token. Sign-in is rate limited. Sessions expire and can be revoked.
- **Tenant isolation, two layers:** every tenant table has `organization_id` and every query
  is scoped in the repository layer; PostgreSQL row-level security enforces the same rule.
  The API connects as a non-owner role and sets the current organization per transaction.
- **Permissions** are `module:action` (view, create, update, delete, approve, execute,
  export). Roles are per organization, created from templates: Organization Administrator,
  Operations Manager, Shipment Operator, Finance, Compliance, Analyst/Viewer. Administrators
  can edit a role's permissions.
- **Data scope:** a membership can be limited to specific projects. Projects are operational
  workspaces.
- **Audit:** actor, organization, action, record, before/after values, time, correlation ID.
  The application database role cannot update or delete audit rows.
- Administrators manage users by creating them with a temporary password (no email is sent).

## 7. Shipments

**Fields:** reference (unique per organization), external tracking number, project, mode
(parcel, road, air, ocean), service level, shipper, consignee, pickup, origin, destination,
delivery address, items, packages (count, weight, dimensions, with units), declared value
(with ISO currency), carrier and service, planned pickup, estimated delivery (with history),
actual delivery, internal notes, data origin (`manual`, `import`, `seed`, `simulated`).

**Costs:** quoted, estimated and actual amounts stored separately, each with currency.

**Status transitions.** Anything not listed is rejected.

| From | To |
|---|---|
| Draft | Ready for Dispatch, Cancelled |
| Ready for Dispatch | Draft, Booked, Cancelled |
| Booked | Pickup Scheduled, Cancelled |
| Pickup Scheduled | Picked Up, Exception, Cancelled |
| Picked Up | In Transit, Exception, Damaged, Lost |
| In Transit | At Facility, Customs Hold, Out for Delivery, Delayed, Exception, Damaged, Lost |
| At Facility | In Transit, Customs Hold, Out for Delivery, Delayed, Exception, Damaged, Lost |
| Customs Hold | In Transit, At Facility, Returned, Delayed, Exception |
| Delayed | In Transit, At Facility, Customs Hold, Out for Delivery, Exception, Lost, Damaged |
| Exception | In Transit, At Facility, Out for Delivery, Delayed, Returned, Lost, Damaged, Cancelled |
| Out for Delivery | Delivered, Delivery Attempted, Exception, Damaged, Lost |
| Delivery Attempted | Out for Delivery, Delivered, Returned, Exception |
| Damaged | In Transit, Returned |
| Delivered, Lost, Cancelled, Returned | (final) |

- Cancelling and deleting need their own permissions. Only drafts can be deleted (soft).
- Updates use a version number so two editors cannot silently overwrite each other.
- Every status change writes status history and a timeline event with its source.
- Duplicate check: reference is always unique; the same carrier plus tracking number is
  blocked or warned according to an organization setting.

## 8. Events and simulator

- One ingestion service is used by manual actions and the simulator, and later by carrier
  adapters. An event has event time, received time, normalized code, description, location,
  source, external ID and raw payload.
- Duplicate events (same source and external ID) are ignored.
- An event that arrives out of order, or implies an invalid transition, is kept on the
  timeline but does not change the status.
- The simulator advances selected shipments through realistic events from a fixed random
  seed, including delays, customs holds, failed attempts and deliveries. Reset rebuilds the
  demo organization only and is refused for any other.

## 9. Control Tower

- Counts: total, by status, in transit, delivered, pending pickup, delayed, at risk,
  exception.
- Trends: on-time delivery, shipment volume, shipping cost (shown per currency, no
  conversion).
- Carrier summary, recent events, map of shipment locations (Leaflet; city coordinates come
  from a built-in mock geocoder; the map tile address is configurable).
- Filters: date range (shipment creation date), project, origin, destination, carrier,
  status, mode. One filter object drives every widget, and each number links to a shipment
  list with the same filters.
- **Delayed:** status is Delayed, or estimated delivery has passed and it is not delivered,
  cancelled, returned or lost.
- **At risk** (simple rule until Phase 3, shown in a tooltip): not delayed, and either in
  Customs Hold, Delivery Attempted or Exception, or due within 48 hours and not yet picked up.
- **On time:** actual delivery date is on or before the estimate that was current at pickup.
- Every screen with seeded or simulated data shows a visible label.

## 10. CSV import and export

- Import: template download, validate first with per-row errors, then commit the valid rows.
  Limits: 2 MB, 2,000 rows. Imported shipments start as Draft.
- Export: honours current filters and permissions, and neutralizes spreadsheet formulas.

## 11. Screens

Sign-in, organization selection, Control Tower, shipment list, shipment detail (overview,
timeline, history, notes), shipment creation wizard, CSV import, carriers list and profile,
users, roles, projects, organization settings, audit log. Each has loading, empty, error and
success states. Desktop first, responsive, keyboard accessible.

## 12. Testing and delivery

- API: pytest against a real PostgreSQL, including tenant isolation on every endpoint,
  permission matrix, status transitions, event idempotency, dashboard reconciliation.
- Web: Vitest for components; Playwright for sign-in, create shipment, simulate, drill-down
  and role restrictions.
- GitHub Actions runs lint, type checks and tests.
- Docs: README, architecture, database design, security, testing, demo scenarios, ADRs.
- Delivered as two plans in order: **A. Foundation** (scaffold, identity, permissions, audit,
  app shell) and **B. Core logistics** (carriers, shipments, events, simulator, dashboard,
  CSV). Each ends with working, tested software.

## 13. Performance targets

Reads p95 under 500 ms, writes under 800 ms, dashboard under 3 s on the seeded data set
(2 demo organizations, about 500 shipments). Lists are paginated and filtered on the server.

## 14. Left to the builder

Table and index details, API route naming, component layout and visual styling.
