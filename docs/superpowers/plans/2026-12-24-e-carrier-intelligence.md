# Carrier Rates, Performance and Comparison Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Price shipments from rate cards, measure carrier performance, and compare options with an explained suggestion.

**Architecture:** A new `app/pricing/` module (pure price rules, rate cards, saved shipment prices) and `app/performance/` module (figures from shipment records, pure ranking). Everything is calculated on request; only the price used for a shipment is stored.

**Tech Stack:** FastAPI, SQLAlchemy 2, Alembic, PostgreSQL 17, pytest; Next.js 16, Vitest, Playwright. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-12-24-carrier-intelligence-design.md`

## Global Constraints

- Money and weight are `Decimal`, never float. Each charge line is rounded half up to 0.01.
- lb → kg `0.45359237`; in → cm `2.54`. Default divisors: parcel 5000, air 5000, road 3000, ocean 1000.
- A figure resting on fewer than 10 shipments has no value and reads "Not enough data".
- Every new table: `organization_id`, composite same-organization foreign keys, forced row-level security with `tenant_isolation`. The worker role gets no access.
- Every shipment read starts from `shipments.repository.visible`. Out of scope reads as 404.
- Access: rates, performance, comparison `carriers:view` (plus `shipments:view` for shipment figures); manage rate cards `carriers:update`; recalculate `shipments:update`; default priority `organization:update`. No new permissions.
- Seeded rates are labelled "Demo rates" wherever used. No currency conversion.
- CSV: existing limits (2 MB, 2,000 rows), all or nothing, `safe_cell` on output.
- Tests first, watched failing. Commits carry no AI or co-author trailers. Work on `feat/carriers`.
- Next.js 16.5 differs from older versions: read `node_modules/next/dist/docs/` before using an unfamiliar feature.

## Plan rulings (details the spec did not settle)

- `carrier_services` gains `is_active` so a service with used cards can be deactivated.
- "Pickup date" for performance is the first `picked_up` entry in status history; shipments never picked up are outside every figure.
- The demo's "two services with 10+ deliveries per mode" holds at the default demo size (500), not at smaller test sizes.

## Review Focus

- Two people adding overlapping cards at once: one is refused.
- Packages without dimensions, in lb and inches, or very large: a price or a clear reason, never a crash.
- No card for a route, or cards in two currencies: comparison says so and never ranks across currencies.
- A project-limited user: figures, underperformance flags and drill-downs count only their projects.
- A CSV with formula text, bad numbers or unordered bands: errors by row, nothing saved.

## File Structure

```text
apps/api/app/pricing/      rules.py (pure), models.py, service.py, csv_io.py, schemas.py, router.py
apps/api/app/performance/  metrics.py, ranking.py (pure), compare.py, schemas.py, router.py
apps/api/migrations/versions/0006_pricing.py
apps/web/src/app/(app)/carriers/{performance,compare}/page.tsx
apps/web/src/components/{rate-cards,shipment-price}.tsx
```

---

### Task 1: Price rules

**Files:** Create `app/pricing/{__init__,rules}.py`; test `tests/test_pricing_rules.py`.

**Interfaces — Produces:**
- `Package(count: int, weight: Decimal, weight_unit: str, length, width, height: Decimal | None, dimension_unit: str | None)`
- `Band(up_to_kg: Decimal | None, per_kg: Decimal)`, `Surcharge(name: str, kind: 'percent'|'fixed', value: Decimal, always: bool)`
- `Card(currency: str, minimum_charge: Decimal, divisor: int, bands: list[Band], surcharges: list[Surcharge])`
- `Line(code: 'freight'|'surcharge', label: str, amount: Decimal)`
- `Price(actual_kg, volume_kg, chargeable_kg, rate_per_kg, minimum_applied: bool, missing_dimensions: bool, lines: list[Line], total: Decimal, currency: str)`
- `price(card: Card, packages: list[Package]) -> Price | None` (None with no packages)
- `DEFAULT_DIVISOR: dict[str, int]`; `check_bands(bands) -> None` raising `ValueError` unless limits strictly rise and only the last is open-ended.

Weight and dimensions are per package, multiplied by `count`. Chargeable = max(total actual, total volume), to 0.001 kg. The band is the first with `chargeable <= up_to_kg`. Freight is raised to the minimum; percentages apply to the freight line; only `always` surcharges produce lines.

- [ ] **Step 1: Write failing tests** (card: bands 100→2.40, 500→1.90, open→1.50; minimum 80.00; fuel 12% always; remote 25.00 not always; divisor 3000)

```python
def test_the_whole_weight_is_priced_at_its_band(): ...   # 100 kg -> 240.00; 100.001 kg -> 190.00
def test_the_minimum_charge_applies_before_percentages(): ...  # 10 kg -> freight 80.00, fuel 9.60, total 89.60
def test_bulky_goods_are_charged_by_volume(): ...  # 2 × 10 kg, 100×60×50 cm each -> volume 200 kg, freight 380.00
def test_pounds_and_inches_are_converted(): ...
def test_packages_without_dimensions_count_by_weight_and_say_so(): ...
def test_conditional_surcharges_are_not_in_the_expected_price(): ...
def test_each_line_is_rounded_half_up(): ...   # 0.005 -> 0.01
def test_no_packages_means_no_price(): ...
def test_bands_must_rise_and_end_open(): ...
def test_very_large_values_do_not_overflow(): ...  # 100_000 packages of 999999999.999 kg
```

- [ ] **Step 2:** `uv run pytest tests/test_pricing_rules.py` — Expected: FAIL (no `app.pricing`).
- [ ] **Step 3:** Implement; no database imports.
- [ ] **Step 4:** Run again — PASS. **Commit** `feat(api): freight price rules`.

---

### Task 2: Tables

**Files:** Create `app/pricing/models.py`, `migrations/versions/0006_pricing.py`; modify `app/carriers/models.py`, `app/all_models.py`; test `tests/test_rls_pricing.py`.

**Interfaces — Produces:**
- `RateCard(TenantRow)`: `carrier_service_id, origin_country, destination_country, currency, valid_from, valid_to, minimum_charge, divisor, bands JSONB, surcharges JSONB, data_origin, created_at`. Cascades from its service. Index `(organization_id, origin_country, destination_country)`.
- `ShipmentPrice(ShipmentChild)`: `rate_card_id` (no cascade: a used card cannot be deleted), `priced_on, basis JSONB, lines JSONB, total, currency, reason ('auto'|'manual'), created_at (clock_timestamp), created_by`.
- `CarrierService.is_active: bool` default true.

- [ ] **Step 1: Failing tests:** rows invisible without and across organization context; a card cannot use another organization's service; a price cannot use another organization's card; a card with a price cannot be deleted; deleting the shipment removes its prices; the worker role cannot read either table; downgrade to 0005 and upgrade again works.
- [ ] **Step 2:** `uv run pytest tests/test_rls_pricing.py` — FAIL. **Step 3:** Implement. **Step 4:** run it with `tests/test_rls_risk.py tests/test_carriers.py` — PASS. **Commit** `feat(api): rate card and price tables`.

---

### Task 3: Rate card endpoints and CSV import

**Files:** Create `app/pricing/{service,csv_io,schemas,router}.py`; modify `app/main.py`, `app/carriers/{router,schemas,service}.py`; test `tests/test_rate_cards.py`.

**Interfaces — Produces:**
- `RateCardIn{carrier_service_id, origin_country, destination_country, currency, valid_from, valid_to, minimum_charge, divisor: int | None, bands (1–20), surcharges (0–20)}`; `RateCardOut` adds `id, carrier_id, service_name, used: bool, last_priced_on, is_demo: bool`.
- `GET /carriers/{id}/rate-cards`; `POST /rate-cards`; `PUT /rate-cards/{id}` (unused only); `PATCH /rate-cards/{id}` `{valid_to}`; `DELETE /rate-cards/{id}`; `GET /rate-cards/import-template`; `POST /rate-cards/import?commit=`.
- `PATCH /carriers/{id}/services/{service_id}` `{is_active}`.
- `service.card_for(db, org_id, service_id, origin, destination, on: date) -> RateCard | None`; `service.to_card(row: RateCard) -> rules.Card`.
- Errors: `overlapping_card` 409, `card_in_use` 409, `invalid_card` 422.
- CSV columns: `carrier_code, service, origin_country, destination_country, currency, valid_from, valid_to, minimum_charge, divisor, band_up_to_kg, per_kg, surcharge_name, surcharge_kind, surcharge_value, surcharge_always`. Rows sharing code, service, route and `valid_from` make one card; card-level cells must agree.

Overlap is checked while holding a row lock on the carrier service. Every write is audited.

- [ ] **Step 1: Failing tests**

```python
def test_add_list_and_delete_a_card(ctx): ...
def test_periods_for_one_service_and_route_cannot_overlap(ctx): ...   # shared end day overlaps
def test_two_cards_added_at_once_cannot_both_win(ctx): ...
def test_a_used_card_can_only_have_its_end_date_moved(ctx): ...        # not before last_priced_on
def test_services_and_carriers_with_used_cards_cannot_be_deleted(ctx): ...
def test_bad_bands_dates_and_amounts_are_refused(ctx): ...
def test_viewers_read_cards_but_cannot_change_them(ctx): ...
def test_import_saves_all_or_nothing_with_row_errors(ctx): ...         # formula text, bad number, unordered bands
def test_another_organizations_card_reads_as_404(ctx): ...
```

- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** run with `tests/test_carriers.py tests/test_csv.py` — PASS. **Commit** `feat(api): rate cards and import`.

---

### Task 4: Saved shipment price

**Files:** Modify `app/pricing/service.py`, `app/shipments/{service,router,schemas}.py`; test `tests/test_shipment_price.py`.

**Interfaces — Produces:**
- `service.reprice(db, shipment, *, reason: str, actor_id) -> str | None` — saves a price when it differs from the latest; returns the missing reason `'no_service'|'no_packages'|'no_rate_card'` or None.
- `ShipmentDetail.price: PriceOut | None` (latest, with card id, currency, lines, weights, `priced_on, created_at, reason, is_demo, missing_dimensions`), `price_history: list[PriceOut]`, `price_missing: str | None`.
- `POST /shipments/{id}/price` → `ShipmentDetail` (reason `manual`).

Automatic pricing runs in `add_shipment` and `update` only while status is `draft, ready_for_dispatch, booked, pickup_scheduled`, after packages are written. Date = `planned_pickup` or today. Route = the shipment's countries. Never changes `ShipmentCost`.

- [ ] **Step 1: Failing tests**

```python
def test_a_shipment_is_priced_when_it_has_service_packages_and_a_card(ctx): ...  # exact total
def test_changing_weight_before_pickup_adds_a_price_and_keeps_the_old(ctx): ...
def test_an_unrelated_edit_adds_nothing(ctx): ...
def test_after_pickup_the_price_is_frozen_until_recalculated(ctx): ...
def test_the_reason_for_no_price_is_given(ctx): ...   # the three codes
def test_pricing_never_touches_entered_costs(ctx): ...
def test_recalculate_needs_update_permission_and_project_access(ctx): ...
def test_csv_import_and_document_shipments_are_priced(ctx): ...
```

- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** run with `tests/test_shipments.py tests/test_document_sets.py tests/test_csv.py` — PASS. **Commit** `feat(api): price shipments from rate cards`.

---

### Task 5: Performance figures

**Files:** Create `app/performance/{__init__,metrics,schemas,router}.py`; modify `app/main.py`; test `tests/test_performance.py`.

**Interfaces — Produces:**
- `metrics.Filters(origin_country, destination_country, mode, carrier_id, carrier_service_id, start: date, end: date)`; default the last 365 days.
- `metrics.figures(context, filters, group: 'carrier'|'service') -> list[GroupFigures]`, each with `on_time, transit_days, delay_rate, exception_rate: Figure{value: float|None, count: int, previous: float|None}` and `average_cost: list[{currency, value: Decimal|None, count}]`.
- `metrics.underperforming(context, filters) -> list[{carrier_id, origin_country, destination_country, mode, on_time, route_on_time, count}]` (≥10 points below, both on ≥10).
- `metrics.shipments_query(context, filters, metric) -> Select` — exactly the shipments a figure rests on.
- `GET /performance?group=&…`; `GET /performance/shipments?metric=&…` → `Page[ShipmentOut]`.

Definitions as in spec §7. On-time uses `repo.MEASURABLE` / `repo.ON_TIME`. Previous period = same length ending the day before `start`.

- [ ] **Step 1: Failing tests** (build shipments with status history directly)

```python
def test_on_time_and_transit_are_over_delivered_shipments(ctx): ...
def test_delay_and_exception_rates_are_over_all_picked_up_shipments(ctx): ...
def test_nine_shipments_is_not_enough_and_ten_is(ctx): ...
def test_cost_is_averaged_per_currency(ctx): ...
def test_the_previous_period_is_reported_beside_the_current(ctx): ...
def test_an_underperforming_route_needs_ten_points_and_ten_shipments(ctx): ...
def test_the_drill_down_lists_exactly_the_shipments_counted(ctx): ...
def test_project_limits_and_organizations_apply_to_every_figure(ctx): ...
def test_never_picked_up_deleted_and_no_carrier_are_left_out(ctx): ...
```

- [ ] **Step 2:** FAIL. **Step 3:** Implement with grouped SQL, not one query per carrier. **Step 4:** PASS. **Commit** `feat(api): carrier performance figures`.

---

### Task 6: Comparison and default priority

**Files:** Create `app/performance/{ranking,compare}.py`; modify `app/performance/{schemas,router}.py`, `app/identity/{schemas,service}.py`; test `tests/test_ranking.py`, `tests/test_compare.py`.

**Interfaces — Produces:**
- `ranking.Option(service_id, carrier_name, service_name, total: Decimal|None, currency: str|None, transit_days: int, on_time: float|None, on_time_count: int, meets_date: bool|None)`
- `ranking.rank(options, priority: 'cost'|'speed'|'reliability') -> Ranking(ordered: list[Option], suggested: UUID|None, explanation: list[str])`
- `POST /compare` with `{shipment_id}` or `{origin_country, destination_country, mode, packages, pickup_date}`, plus `arrive_by?, priority?` → `{priority, options (with price lines), suggested, explanation, demo_rates: bool}`.
- `OrganizationOut.carrier_priority` (default `'cost'`); `OrganizationUpdateIn.carrier_priority`.

Options: active services of active carriers in the mode; price from `card_for` and `rules.price`; no card → listed, "No rate on file". Ranked currency = the one with most priced options (tie: alphabetical); others follow, unranked. Tie-breaks per spec §8. Meets date = `pickup + transit_days <= arrive_by`; options that miss are never suggested.

Explanation sentences: what won (`"Cheapest at USD 694.00"`, `"Fastest at 3 days"`, `"Most reliable: 88% on time of 42"`), what it gives up against the next option, and each kind of missing data. No suggestion: say why.

- [ ] **Step 1: Failing tests**

```python
def test_each_priority_orders_by_its_figure_with_tie_breaks(): ...
def test_reliability_needs_enough_data_to_suggest(): ...
def test_other_currencies_are_listed_but_not_ranked(): ...
def test_options_missing_the_arrival_date_are_not_suggested(): ...
def test_the_explanation_names_the_trade_off_and_the_gaps(): ...
def test_compare_from_a_shipment_uses_its_route_weight_and_date(ctx): ...
def test_compare_with_typed_details_and_a_route_without_cards(ctx): ...
def test_the_default_priority_is_the_organizations_and_can_be_overridden(ctx): ...
def test_compare_changes_nothing_and_respects_project_access(ctx): ...
```

- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS, then `uv run pytest`, `ruff check`, `ruff format --check`, `mypy app`; regenerate `openapi.json` and `pnpm gen:api`. **Commit** `feat(api): carrier comparison`.

---

### Task 7: Demo data

**Files:** Modify `app/demo/{data,logistics}.py`; test `tests/test_seed.py`.

Invented USD cards (`data_origin='seed'`, valid from one year back, open for a year ahead) for every seeded service on the demo routes. About 80% of shipments on four busy routes, with service chosen from those with a card. Packages get dimensions. Quoted = card price; actual = price × 0.95–1.25. Each shipment with a card gets a saved price dated on its pickup. `clear` removes shipments before carriers. Keep every existing scenario.

- [ ] **Step 1: Failing tests:** every seeded service has a card on each busy route; quoted equals the saved price; some actuals exceed it; at `demo_shipments=500` (monkeypatched) each mode has a route with two services on ≥10 deliveries; reset still works and is repeatable.
- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** `uv run pytest` — PASS (change old expectations only where the new data requires, and say why in the commit). **Commit** `feat(api): demo rate cards and priced history`.

---

### Task 8: Screens

**Files:** Create the two pages, `components/{rate-cards,shipment-price}.tsx` and their tests; modify `carriers/page.tsx`, `carriers/[id]/page.tsx`, `shipments/[id]/page.tsx`, `admin/organization/page.tsx`, `components/app-shell.tsx`.

**Produces:** `/carriers/performance` (filters, figures with counts, change, underperforming flags; each figure opens its shipments on the page); `/carriers/compare` (accepts `?shipment=`); rate cards on the carrier page with add, end date, delete, CSV import; "Expected from rate card" on the shipment with lines, weights, missing reason, Recalculate and "Compare carriers"; default priority on the organization page.

- [ ] **Step 1: Failing component tests**

```tsx
it("shows each charge line and the chargeable weight")
it("says why there is no price")
it("reads Not enough data with the count")
it("marks the suggested option and shows the reasons")
it("labels demo rates")
it("hides rate card changes without permission")
```

- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** `pnpm test`, `pnpm lint`, `pnpm typecheck` — clean. **Commit** `feat(web): rates, performance and comparison screens`.

---

### Task 9: End to end and documentation

**Files:** Create `apps/web/e2e/carriers.spec.ts`; modify `README.md`.

- [ ] **Step 1: Browser tests:** administrator adds a rate card; compares from a shipment and sees a suggestion with reasons; opens the shipments behind a figure; a viewer sees rates but no change controls.
- [ ] **Step 2:** `pnpm e2e` — all pass. **Step 3:** README: pricing rules, performance definitions, demo rates, migration step. **Step 4:** all checks clean. **Commit** `test: carrier intelligence end to end; docs`.
