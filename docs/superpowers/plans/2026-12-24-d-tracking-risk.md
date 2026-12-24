# Tracking and Delay Risk Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Flag shipments likely to be late, with explained and evidenced findings, and keep a history that can be compared with what happened.

**Architecture:** A new `app/risk/` module: pure timeline and rule functions, one `assess` service that stores results, triggers in event intake and shipment edits, and a sweep inside the existing worker. A carrier adapter sits in front of the simulator.

**Tech Stack:** FastAPI, SQLAlchemy 2, Alembic, PostgreSQL 17, pytest; Next.js 16, Vitest, Playwright. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-12-24-tracking-risk-design.md`

## Global Constraints

- Events enter only through `tracking.ingest`; a duplicate changes nothing.
- Every tenant table: `organization_id`, composite same-organization foreign keys, `ENABLE` and `FORCE ROW LEVEL SECURITY` with the `tenant_isolation` policy.
- Every screen query starts from `shipments.repository.visible`, so organization and project scope apply. Out of scope reads as 404.
- Permission `shipments:view` to read risk. Changing stale limits needs `organization:update`. No new permission.
- Stale limits (hours): parcel 24, road 48, air 24, ocean 120. Sweep interval 15 minutes.
- Points: overdue step 40 (once), problem status (`customs_hold`, `delivery_attempted`, `exception`) 40, stale 30, not picked up and estimate within 2 days 30, at facility or customs over 48 h 20, carrier on time under 70% with at least 10 deliveries 10.
- Level: `high` ≥ 60, `medium` ≥ 30, else `low`. At risk = medium or high and not delayed.
- Confidence: `high` = carrier timeline and fresh tracking; `medium` = one missing; `low` = both. Before pickup, tracking counts as fresh.
- A possible window is labelled "Estimate, not a carrier commitment" and never changes `estimated_delivery`.
- Stale never makes a shipment "Delayed". Updating risk never changes `version` or `updated_at`.
- A failed check never rejects an event, and logs no shipment contents.
- Tests first, watched failing. Commits carry no AI or co-author trailers. Work on `feat/tracking`.
- Next.js 16.5 differs from older versions: read `node_modules/next/dist/docs/` before using an unfamiliar feature.

## Plan rulings (details the spec did not settle)

- The current factors, window and confidence are refreshed at every check and kept on the shipment. A history row is added only when level, confidence or the set of factor codes changes.
- Stale limits are stored in `risk_settings`, not organization settings, so the worker needs no access to `organizations`.
- A carrier's on-time figure is calculated within the shipment's project, so no factor reveals another project's numbers.
- A warning counts in the warning record only if made on or before the due date (`estimate_at_pickup`, else `estimated_delivery`).

## Review Focus

- A sweep and an incoming event on one shipment: the later state wins, no stale "at risk" on a delivered shipment.
- A shipment with no carrier service, no pickup date or no estimate: assessed without error, lower confidence.
- An event dated in the future or far in the past: no crash, no negative age shown.
- A sweep over thousands of shipments: batched, and one bad shipment does not stop the rest.
- A project-limited user: risk list, record and counts include only their projects.

## File Structure

```text
apps/api/app/risk/
  timeline.py    expected steps (pure)
  rules.py       factors, level, confidence, window (pure)
  models.py      RiskAssessment, RiskSettings
  service.py     load inputs, assess, store, queries
  sweep.py       claim an organization and check it
  schemas.py, router.py
apps/api/app/tracking/adapters.py          carrier adapter and simulated carrier
apps/api/migrations/versions/0005_risk.py
apps/web/src/app/(app)/risk/page.tsx
apps/web/src/components/{risk-card,shipment-timeline}.tsx
```

---

### Task 1: Expected timeline and risk rules

**Files:**
- Create: `apps/api/app/risk/{__init__,timeline,rules}.py`
- Test: `apps/api/tests/test_risk_rules.py`

**Interfaces — Produces:**
- `timeline.Step(code: str, due: date, met_at: datetime | None)` with `code` in `picked_up, on_the_way, halfway, delivered`.
- `timeline.expected(planned_pickup: date | None, transit_days: int | None, events: list[Seen]) -> list[Step]` where `Seen(id: UUID, code: str, at: datetime)`. Empty list when there is no transit time, or neither a pickup event nor a planned date.
- `rules.STALE_HOURS: dict[str, int]`
- `rules.Inputs(status, mode, today: date, now: datetime, planned_pickup, estimated_delivery, status_since: datetime | None, transit_days, events: list[Seen], stale_hours: int, carrier_on_time: tuple[int, int] | None)` (`(on_time, delivered)`)
- `rules.Factor(code, points: int, text: str, evidence: dict)`; codes `overdue_step, problem_status, stale, pickup_soon, long_wait, carrier_record`
- `rules.Result(level, score, confidence, stale: bool, factors: list[Factor], window: tuple[date, date] | None, basis: dict, steps: list[Step])`
- `rules.evaluate(inputs: Inputs) -> Result | None` (`None` for finished statuses)

A step is met by its own event code or any later one (codes per step: picked_up ← `picked_up`; on_the_way ← `departed`; halfway ← `arrived_at_facility, customs_hold, customs_released`; delivered ← `delivered`; `out_for_delivery, delivery_attempted` satisfy everything before delivered). Start = date (UTC) of the first pickup event, else planned pickup. A step is overdue when `today > due` and unmet. Stale applies to `IN_TRANSIT`, `customs_hold, delayed, exception, delivery_attempted, damaged`, and is `now - newest event > stale_hours`; with no events it is stale.

- [ ] **Step 1: Write failing tests** (fixed `NOW = datetime(2026, 3, 2, 12, tzinfo=UTC)`)

```python
def test_steps_follow_the_carrier_transit_days():
    steps = expected(date(2026, 2, 27), 5, [])
    assert [(s.code, s.due) for s in steps] == [
        ("picked_up", date(2026, 2, 27)), ("on_the_way", date(2026, 2, 28)),
        ("halfway", date(2026, 3, 2)), ("delivered", date(2026, 3, 4))]   # month end
def test_short_services_have_no_halfway_step(): ...          # transit 2
def test_the_actual_pickup_date_moves_the_later_steps(): ...
def test_a_later_event_meets_earlier_steps(): ...            # out_for_delivery meets on_the_way, halfway
def test_due_today_is_not_overdue(): ...
def test_only_the_worst_overdue_step_scores(): ...           # one overdue_step factor, 40, evidence has step and due
def test_quiet_longer_than_the_limit_is_stale(): ...         # 48h01m stale, 47h59m not, limit 48
def test_stale_alone_is_medium(): ...                        # score 30
def test_problem_status_and_stale_is_high(): ...             # 70
def test_pickup_due_within_two_days_is_medium(): ...         # booked, estimate today+2; today+3 is low
def test_waiting_over_two_days_at_a_facility_scores(): ...
def test_poor_carrier_record_needs_ten_deliveries(): ...     # (6, 9) none; (6, 10) 10 points; (7, 10) none
def test_confidence_reflects_what_is_known(): ...            # high / medium / low
def test_window_is_estimate_plus_days_overdue(): ...         # None when nothing overdue or no timeline
def test_missing_data_does_not_fail(): ...                   # no service, pickup, estimate or events
def test_future_dated_event_is_not_stale(): ...
def test_finished_shipments_have_no_risk(): ...              # delivered, lost, cancelled, returned -> None
```

Factor sentences are plain and cite figures, e.g. `"Halfway was due 28 Feb and has not been reported (2 days overdue)"`, `"No tracking update for 3 days (limit 48 hours)"`.

- [ ] **Step 2: Run** `uv run pytest tests/test_risk_rules.py` — Expected: FAIL (no `app.risk`).
- [ ] **Step 3: Implement.** No database imports in either module; `app.shipments.status` is allowed.
- [ ] **Step 4: Run again** — Expected: PASS. **Commit** `feat(api): expected timeline and delay-risk rules`.

---

### Task 2: Tables and worker access

**Files:**
- Create: `app/risk/models.py`, `migrations/versions/0005_risk.py`
- Modify: `app/shipments/models.py`, `app/all_models.py`, `app/identity/service.py` (`create_organization` adds a `RiskSettings` row)
- Test: `tests/test_rls_risk.py`

**Interfaces — Produces:**
- `Shipment.risk_level: str | None`, `risk_score: int | None`, `risk_stale: bool` (default false), `risk_checked_at`, `risk: dict | None` (JSONB `{confidence, factors, window, basis}`). Index `(organization_id, risk_level)`.
- `RiskAssessment(ShipmentChild)`: `assessed_at, level, score, confidence, factors JSONB, window_from, window_to, basis JSONB, trigger ('event'|'edit'|'sweep')`, index `(organization_id, shipment_id, assessed_at)`.
- `RiskSettings(TenantRow)`: unique `organization_id`; `stale_hours JSONB default {}`, `next_run_at timestamptz default now()`.

Migration: backfills one `risk_settings` row per organization (lift `FORCE` around it as 0003 does). `logistics_app` gets the usual four rights. `logistics_worker` gets `SELECT, UPDATE` on `risk_settings` with a `USING (true)` policy, as `document_jobs` has; `SELECT` on `shipments, shipment_events, carriers, carrier_services, risk_assessments`; `INSERT` on `risk_assessments`; `UPDATE (risk_level, risk_score, risk_stale, risk_checked_at, risk)` on `shipments`. `tenant_isolation` covers the rest.

- [ ] **Step 1: Write failing tests**

```python
def test_assessments_are_invisible_without_the_organization_context(two_orgs): ...
def test_an_assessment_cannot_point_at_another_organizations_shipment(two_orgs): ...  # IntegrityError
def test_the_worker_sees_every_schedule_but_no_shipments_until_it_sets_a_context(two_orgs): ...
def test_the_worker_may_write_only_the_risk_columns(two_orgs): ...
    # update risk_level works; update status raises ProgrammingError
def test_the_worker_still_cannot_read_users_or_organizations(): ...
def test_every_organization_gets_a_schedule_row(): ...     # created and, after downgrade/upgrade, backfilled
```

- [ ] **Step 2: Run** `uv run pytest tests/test_rls_risk.py` — Expected: FAIL.
- [ ] **Step 3: Implement** models and migration (with a working `downgrade`).
- [ ] **Step 4: Run** `uv run pytest tests/test_rls_risk.py tests/test_rls_documents.py tests/test_rls_core.py` — Expected: PASS. **Commit** `feat(api): risk tables and worker access`.

---

### Task 3: Assess and trigger on change

**Files:**
- Create: `app/risk/service.py`
- Modify: `app/tracking/service.py`, `app/shipments/service.py`
- Test: `tests/test_risk_assessment.py`

**Interfaces:**
- Consumes: `rules.evaluate`, Task 2 models.
- Produces:
  - `service.assess(db, shipment, now: datetime, trigger: str) -> None` — the caller holds the row lock. Writes the cached columns, adds history per the plan ruling, clears level and stale for finished shipments (history kept).
  - `service.assess_safely(db, shipment, now, trigger) -> None` — `assess` in a savepoint; on error rolls back the savepoint and logs the exception type and traceback frames only.
  - `service.check_organization(db, org_id, now, trigger='sweep', batch=100) -> int` — non-finished, not deleted shipments, locked in batches in id order; commits per batch.
  - `ingest(db, shipment, data, actor_id, *, check: bool = True)`.

`ingest` calls `assess_safely` after its flush for every non-duplicate when `check`. `add_shipment` and `update` call it with `'edit'` (update only when `planned_pickup, estimated_delivery, carrier_id` or `carrier_service_id` changed).

- [ ] **Step 1: Write failing tests**

```python
def test_an_exception_event_makes_a_shipment_at_risk_with_evidence(ctx): ...
    # risk_level 'medium'; one history row; factor evidence holds the event id
def test_a_duplicate_event_adds_nothing(ctx): ...
def test_history_grows_only_when_the_finding_changes(ctx): ...     # assess twice a day apart -> 1 row
def test_delivery_clears_the_current_risk_and_keeps_history(ctx): ...
def test_checking_does_not_change_version_or_updated_at(ctx): ...
def test_editing_the_estimate_rechecks(ctx): ...
def test_a_failing_check_does_not_reject_the_event(ctx, monkeypatch): ...
    # evaluate raises; event stored, status applied, log holds no shipment reference
def test_carrier_record_uses_only_the_shipments_project(ctx): ...
def test_one_bad_shipment_does_not_stop_the_organization_check(ctx, monkeypatch): ...
```

- [ ] **Step 2: Run** `uv run pytest tests/test_risk_assessment.py` — Expected: FAIL.
- [ ] **Step 3: Implement.** Stale limit = stored override for the mode, else `STALE_HOURS`. Load carrier figures once per `(carrier, project)` within a batch.
- [ ] **Step 4: Run** `uv run pytest tests/test_risk_assessment.py tests/test_events.py tests/test_shipments.py` — Expected: PASS. **Commit** `feat(api): assess risk when a shipment changes`.

---

### Task 4: Regular sweep in the worker

**Files:**
- Create: `app/risk/sweep.py`
- Modify: `app/documents/worker.py` (`main` loop)
- Test: `tests/test_risk_sweep.py`

**Interfaces:**
- Consumes: `service.check_organization`.
- Produces: `sweep.INTERVAL = timedelta(minutes=15)`; `sweep.sweep_one(sessions: sessionmaker, now: datetime | None = None) -> bool` — claims one due `risk_settings` row with `FOR UPDATE SKIP LOCKED`, sets `next_run_at = now + INTERVAL`, commits, then `set_context` and `check_organization`. False when nothing is due.

The loop calls `sweep_one(WorkerSession)` each pass, in its own `try`, so a sweep error cannot stop document reading and the reverse.

- [ ] **Step 1: Write failing tests** (run as the worker role)

```python
def test_a_shipment_that_went_quiet_is_flagged_by_the_sweep(ctx): ...
    # in transit, checked while fresh (low), sweep 3 days later -> stale, 'medium', trigger 'sweep'
def test_an_organization_is_swept_once_per_interval(two_orgs): ...   # True, True, False; +15m True
def test_two_sweepers_do_not_take_the_same_organization(two_orgs): ...
def test_the_sweep_skips_delivered_and_deleted_shipments(ctx): ...
def test_a_sweep_waits_for_an_event_in_progress(ctx): ...
    # hold the row lock in a session that delivers it, sweep in a thread, commit: risk stays cleared
def test_the_worker_process_can_sweep_on_its_own(): ...   # subprocess, as test_worker does
```

- [ ] **Step 2: Run** `uv run pytest tests/test_risk_sweep.py` — Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `uv run pytest tests/test_risk_sweep.py tests/test_worker.py` — Expected: PASS. **Commit** `feat(api): sweep shipments for risk`.

---

### Task 5: Carrier adapter, simulator and seed data

**Files:**
- Create: `app/tracking/adapters.py`
- Modify: `app/demo/{simulator,router,logistics}.py`
- Test: `tests/test_adapters.py`, `tests/test_simulator.py`, `tests/test_seed.py`

**Interfaces — Produces:**
- `class TrackingAdapter(Protocol): source: EventSource; def normalize(self, payload: dict[str, Any]) -> EventIn`
- `SimulatedCarrier(carrier_code: str)` implementing it, plus `payload(code: str, at: datetime, city: str, country: str, external_id: str) -> dict` in that carrier's vocabulary. Two or three vocabularies, chosen deterministically from the carrier code; payload stored in `EventIn.raw`.
- No `fetch` or webhook method yet: nothing calls a real carrier (note this in the module docstring).

Simulator: builds each event through the adapter; shipments where `crc32(reference) % 5 == 0` receive nothing, so they go quiet. `/demo/simulate` calls `check_organization` after committing the events. Seed: add scenarios `quiet` (in transit, last event 6 days ago) and `stuck` (at facility for 4 days) after the existing ones in `PATHS`, with small weights; ingest with `check=False` and check the organization once at the end.

- [ ] **Step 1: Write failing tests**

```python
def test_carrier_codes_translate_to_our_codes(): ...          # every lifecycle code round-trips
def test_an_unknown_carrier_code_is_kept_as_information(): ... # code 'info', raw preserved, status unchanged
def test_a_missing_or_bad_field_is_refused(): ...             # ValueError, nothing ingested
def test_simulated_events_keep_the_carriers_payload(ctx): ...
def test_some_shipments_are_left_quiet(ctx): ...
def test_simulating_is_still_repeatable_after_a_reset(ctx): ...
def test_seeded_data_has_stale_and_at_risk_shipments(): ...   # both counts > 0, every one has factors
```

- [ ] **Step 2: Run** the three files — Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `uv run pytest` — Expected: all pass (update existing expectations only where the new scenarios or the new at-risk rule require it, and say why in the commit). **Commit** `feat(api): carrier adapter and richer simulated tracking`.

---

### Task 6: API

**Files:**
- Create: `app/risk/{schemas,router}.py`
- Modify: `app/main.py`, `app/shipments/{repository,router,schemas,service}.py`, `app/dashboard/{service,schemas}.py`, `app/identity/{schemas,service}.py`, `apps/web/openapi.json`, `apps/web/src/lib/schema.d.ts`
- Test: `tests/test_risk_api.py`

**Interfaces — Produces:**
- `repo.at_risk(on)` = `not delayed(on) and risk_level in ('medium','high')`; flag `stale` = `risk_stale`.
- `ShipmentOut` adds `risk_level, risk_stale`. `ShipmentDetail` adds `risk: RiskOut | None` (`level, score, confidence, checked_at, factors, window_from, window_to, basis`), `timeline: list[StepOut]` (`code, due, met_at, state: 'done'|'due'|'missed'`), `assessments: list[AssessmentOut]`. `EventOut` already carries both times and source.
- `GET /risk?level=&stale=&page=` → `Page[RiskRowOut]` (at risk or stale; score descending then reference; `main_reason`, `last_event_at`, `last_event_source`, `confidence`).
- `GET /risk/record` → `{warned, warned_late, late, late_unwarned, median_notice_days: int | None}` over visible delivered shipments.
- `OrganizationOut.stale_hours: dict[Mode, int]` (effective values); `OrganizationUpdateIn.stale_hours: dict[Mode, int] | None`, each 1–720. Saving sets `next_run_at = now()` and is audited.
- `Counts.stale: int`.

- [ ] **Step 1: Write failing tests**

```python
def test_the_risk_list_is_highest_first_and_explains_each_row(ctx): ...
def test_a_delayed_shipment_is_not_also_at_risk(ctx): ...
def test_stale_is_reported_without_delayed(ctx): ...
def test_shipment_detail_shows_timeline_states_and_evidence(ctx): ...
def test_risk_needs_shipments_view(ctx): ...
def test_project_limits_apply_to_list_record_and_counts(ctx): ...
def test_another_organizations_shipment_reads_as_404(ctx): ...
def test_the_record_counts_only_warnings_made_by_the_due_date(ctx): ...
def test_only_an_administrator_changes_stale_limits(ctx): ...     # ops_manager 403; 0 and 721 are 422
def test_dashboard_counts_match_the_filtered_list(ctx): ...
```

- [ ] **Step 2: Run** — Expected: FAIL. **Step 3: Implement**, then regenerate the schema as README line 95 and `pnpm gen:api`.
- [ ] **Step 4: Run** `uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy app` — Expected: clean. **Commit** `feat(api): risk endpoints and stale limits`.

---

### Task 7: Screens

**Files:**
- Create: `src/app/(app)/risk/page.tsx`, `src/components/{risk-card,shipment-timeline}.tsx` and their tests
- Modify: `components/{app-shell,status-badge,shipment-filters}.tsx`, `lib/status.ts`, `app/(app)/page.tsx`, `app/(app)/shipments/[id]/page.tsx`, `app/(app)/shipments/page.tsx`, `app/(app)/admin/organization/page.tsx`

**Interfaces — Consumes:** Task 6 shapes. **Produces:** `<RiskCard risk assessments events />`, `<ShipmentTimeline events steps />`; nav item "Delay risk" at `/risk` needing `shipments:view`; `FlagBadges` gains `stale`; `FLAGS` gains `stale`.

Copy: badge "No recent update"; window "Possible arrival {from} – {to}. Estimate, not a carrier commitment."; record note "Based on simulated data."; empty record "No finished shipments with warnings yet." Levels are written out, never colour alone. Evidence links are anchors to `#event-<id>` or `#step-<code>` in the timeline.

- [ ] **Step 1: Write failing component tests**

```tsx
it("lists every reason and links each to its evidence")
it("labels the arrival window as an estimate and omits it when absent")
it("says so when a shipment has no current risk")
it("shows expected steps in order among events, marked done, due or missed")
it("shows each event's received time and source")
it("shows No recent update separately from Delayed")
```

- [ ] **Step 2: Run** `pnpm test` — Expected: FAIL. **Step 3: Implement.** Dashboard: new "No recent update" tile; reword the "At risk" tile note and badge title to "Missed step, held, quiet or otherwise likely to be late".
- [ ] **Step 4: Run** `pnpm test`, `pnpm lint`, `pnpm typecheck` — Expected: clean. **Commit** `feat(web): delay risk screens and shipment timeline`.

---

### Task 8: End to end and documentation

**Files:**
- Create: `apps/web/e2e/risk.spec.ts`
- Modify: `README.md`

- [ ] **Step 1: Write the browser tests**

```ts
test("simulate, open a finding and follow its evidence")
  // admin@northwind: simulate, Delay risk page, open the first row, reasons visible, evidence link targets an element
test("a viewer sees risk but cannot change stale limits")
```

- [ ] **Step 2: Run** `pnpm e2e` — Expected: all pass, old and new.
- [ ] **Step 3: Document** in README: what the rules are, the stale limits, that the sweep runs in the worker, and that all tracking is simulated.
- [ ] **Step 4: Run all checks** (API and web separately, each under 10 minutes) — Expected: clean. **Commit** `test: delay risk end to end; docs`.
