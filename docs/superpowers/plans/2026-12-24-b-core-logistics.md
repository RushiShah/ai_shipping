# Plan B: Core Logistics Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Carriers, shipments with a controlled lifecycle and timeline, a simulator, the Control Tower dashboard and CSV import/export, on top of the foundation.

**Architecture:** New API modules `carriers`, `shipments`, `tracking`, `dashboard`, `importexport`, plus `demo`. One shipment query builder applies organization, project scope and filters for list, dashboard and export.

**Tech Stack:** As Plan A, plus python-multipart and Leaflet.

**Spec:** `docs/superpowers/specs/2026-12-24-foundation-core-logistics-design.md`

## Global Constraints

- Everything in Plan A's Global Constraints still applies.
- Every new tenant table: `organization_id`, composite FK to its parent, RLS enabled and forced, explicit grants.
- Every shipment read or write goes through `shipments.repository.visible(context)`; another organization or an unpermitted project gives 404.
- Statuses: `draft, ready_for_dispatch, booked, pickup_scheduled, picked_up, in_transit, at_facility, customs_hold, out_for_delivery, delivery_attempted, delivered, delayed, exception, lost, damaged, cancelled, returned`. Transitions exactly as the spec table.
- `data_origin`: `manual | import | seed | simulated`. Modes: `parcel | road | air | ocean`.
- Money is `numeric` with an ISO 4217 code; weights `kg|lb`; dimensions `cm|in`.
- Dates for "today" are UTC.

## Review Focus

1. A project-limited user reaches another project's shipment through list, detail, dashboard, export, import or a child record: always excluded or 404.
2. CSV from Excel: UTF-8 BOM, blank lines, unknown or missing columns, duplicate references inside one file, a file that is not CSV: per-row or per-file errors, never a 500.
3. An export cell starting `= + - @` (user-entered reference or name) opens as text, not a formula.
4. Two people edit the same shipment, or a simulator step lands between load and save: the second save gets `version_conflict`.
5. A dashboard with no shipments, or none delivered: zeros and "no data", no division error.

---

### Task 1: Schema
**Files:** `app/carriers/models.py`, `app/shipments/models.py`, `app/tracking/models.py`, `migrations/versions/0002_core_logistics.py`; test `tests/test_rls_core.py`
**Produces:** `Carrier(code unique per org, modes[], is_active)`, `CarrierService(carrier_id, name, mode, service_level, transit_days)`, `Shipment(project_id, reference unique per org, tracking_number, mode, service_level, status, carrier_id, carrier_service_id, origin_city, origin_country, destination_city, destination_country, planned_pickup, estimated_delivery, estimate_at_pickup, actual_delivery, declared_value, declared_currency, data_origin, version, status_event_time, deleted_at)`, `ShipmentParty`, `ShipmentAddress`, `ShipmentItem`, `ShipmentPackage`, `ShipmentNote`, `ShipmentCost(kind quoted|estimated|actual)`, `ShipmentEstimate`, `StatusHistory`, `ShipmentEvent(unique org+source+external_id)`
- [ ] Failing tests: `test_every_tenant_table_has_forced_rls` (query `pg_class` for every table with `organization_id`), `test_shipment_cannot_reference_another_orgs_project_or_carrier`, model/migration match
- [ ] Implement; run; commit `feat(api): carrier and shipment schema`

### Task 2: Carriers API
**Files:** `app/carriers/{schemas,service,router}.py`; test `tests/test_carriers.py`
**Produces:** `GET/POST /carriers`, `GET/PATCH/DELETE /carriers/{id}`, `POST /carriers/{id}/services`, `DELETE /carriers/{id}/services/{service_id}`; `CarrierOut{id,name,code,modes,service_regions,contact_name,contact_email,is_active,services[]}`
- [ ] Failing tests: create and list; duplicate code (any case) 409; delete in use 409 `carrier_in_use`; other org 404; audit rows; endpoints added to the permission matrix
- [ ] Implement; run; commit `feat(api): carriers`

### Task 3: Shipments, status machine, events
**Files:** `app/shipments/{status,schemas,repository,service,router}.py`, `app/tracking/{schemas,service}.py`; tests `test_status.py`, `test_shipments.py`, `test_events.py`
**Produces:**
- `status.TRANSITIONS: dict[str, frozenset[str]]`, `status.can_transition(a, b) -> bool`, `status.EVENT_STATUS: dict[str, str]`
- `repository.visible(context) -> Select[Shipment]`; `repository.ShipmentFilters(created_from, created_to, project_id, origin, destination, carrier_id, status: list, mode, q, flag: delayed|at_risk|in_transit|pending_pickup|exception)`; `repository.apply_filters(stmt, filters, today: date) -> Select`
- `tracking.service.ingest(db, shipment, EventIn(code, event_time, description, city, country, source, external_id, raw), actor_id) -> IngestResult(event, duplicate: bool, applied: bool)`
- `GET/POST /shipments`, `GET/PATCH/DELETE /shipments/{id}`, `POST /shipments/{id}/status {to, version, description?, city?, country?}`, `POST /shipments/{id}/notes`, `PUT /shipments/{id}/costs`
- `ShipmentDetail` includes parties, addresses, items, packages, notes, costs, estimates, events (chronological), history, `allowed_transitions`, `warnings`

Flags: delayed = status `delayed`, or estimate < today and status not delivered/cancelled/returned/lost. at_risk = not delayed and (status customs_hold/delivery_attempted/exception, or estimate <= today+2 and status ready_for_dispatch/booked/pickup_scheduled). in_transit = picked_up/in_transit/at_facility/out_for_delivery. pending_pickup = ready_for_dispatch/booked/pickup_scheduled. exception = exception/damaged/lost.
- [ ] Failing tests: full transition table (every pair); create/search by reference, tracking number, carrier; `duplicate_reference` 409; duplicate tracking warns or blocks by organization setting; stale `version` 409 `version_conflict`; invalid manual transition 409 `invalid_transition`; cancel needs `shipments:cancel`; delete only drafts; every status change makes history + event with source; duplicate external ID ignored; older or invalid event stored but status unchanged; delivered sets `actual_delivery`, picked_up sets `estimate_at_pickup`; estimate change appends history; project-limited user (Review Focus 1); each flag
- [ ] Implement; run; commit `feat(api): shipments, lifecycle and timeline`

### Task 4: Seed, simulator, reset
**Files:** `app/demo/{data,simulator,router}.py`, modify `seed.py`, `config.py` (`demo_shipments: int = 500`); test `tests/test_simulator.py`
**Produces:** `simulator.advance(db, org_id, steps: int, seed: int) -> int`; `POST /demo/simulate {steps 1..20}`, `POST /demo/reset` (`demo:execute`, demo organizations only, 403 `not_demo` otherwise); `demo.data.CITIES: dict[(city,country), (lat,lng)]`
- [ ] Failing tests: seed gives 4 carriers and the configured number of shipments (70/30 split) with every flag represented and history consistent with status; repeatable; same seed gives same events; simulate creates only `source="simulator"` events through `ingest`; refused for a non-demo org; reset rebuilds that org only and leaves others untouched
- [ ] Implement; run; commit `feat(api): demo data and tracking simulator`

### Task 5: Dashboard API
**Files:** `app/dashboard/{schemas,service,router}.py`; test `tests/test_dashboard.py`
**Produces:** `GET /dashboard` (same filter parameters) -> `{counts{total,by_status,in_transit,delivered,pending_pickup,delayed,at_risk,exception}, on_time{rate|null,on_time,delivered}, monthly[{month,shipments,delivered,on_time}], costs[{month,currency,amount}], carriers[{carrier_id,name,shipments,delivered,on_time_rate|null,delayed}], recent_events[], locations[{shipment_id,reference,status,lat,lng}] (max 500), origins[]}`
On time: `actual_delivery <= coalesce(estimate_at_pickup, estimated_delivery)`. Costs: kind `actual`, by shipment creation month.
- [ ] Failing tests: every count equals the total of `/shipments` with the matching filter (reconciliation); filters apply to all sections; project scope; empty organization (Review Focus 5); under 3 s on the 500-shipment seed
- [ ] Implement; run; commit `feat(api): control tower metrics`

### Task 6: CSV import and export
**Files:** `app/importexport/{csv_io,router}.py`; test `tests/test_csv.py`
**Produces:** `GET /shipments/export` (`shipments:export`), `GET /shipments/import-template`, `POST /shipments/import?commit=bool` (multipart `file`, `shipments:create`) -> `{total_rows, valid_rows, created, errors[{row,column,message}]}`
Columns: `reference, tracking_number, project, mode, service_level, carrier_code, origin_city, origin_country, destination_city, destination_country, planned_pickup, estimated_delivery, declared_value, declared_currency, package_count, weight, weight_unit`. Limits 2 MB, 2,000 data rows.
- [ ] Failing tests: validate creates nothing; commit creates valid rows as `draft` with origin `import`; Review Focus 2 and 3; limits give 413/422; export honours filters and scope
- [ ] Implement; run; commit `feat(api): csv import and export`

### Task 7: Web screens for shipments and carriers
**Files:** `src/app/(app)/shipments/{page,new/page,import/page,[id]/page}.tsx`, `carriers/{page,[id]/page}.tsx`, `src/components/{status-badge,shipment-filters}.tsx`, `src/lib/filters.ts`; test `src/lib/filters.test.ts`, `e2e/shipments.spec.ts`
**Produces:** `filtersFromParams(URLSearchParams) -> Filters`, `filtersToQuery(Filters) -> string` (drill-down links); list filters live in the URL
- [ ] Failing unit tests for filter round-trip; then e2e: create a draft in the wizard, move it through two statuses, see both on the timeline; viewer has no create or status controls; import a two-row file with one bad row
- [ ] Implement; `pnpm lint && pnpm typecheck && pnpm test && pnpm e2e`; commit `feat(web): shipments and carriers`

### Task 8: Web Control Tower
**Files:** replace `src/app/(app)/page.tsx`; `src/components/dashboard/{tiles,charts,map}.tsx`; test `e2e/dashboard.spec.ts`
- [ ] Read the `dataviz` skill before writing chart code
- [ ] Failing e2e: a tile's number equals the record count of the list it links to; simulate adds a recent event; map and demo label visible; a user without `demo:execute` has no simulate button
- [ ] Implement (map tiles from `NEXT_PUBLIC_MAP_TILE_URL`, default OpenStreetMap); run all checks; commit `feat(web): control tower`

### Task 9: Documentation
- [ ] Update README, architecture, database, security, testing; add `docs/DEMO_SCENARIOS.md`, `docs/API_SPECIFICATION.md` (pointer to OpenAPI plus error codes); run every CI command from a fresh database; commit `docs: core logistics`
