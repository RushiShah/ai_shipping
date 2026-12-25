# Freight Invoice Checking Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A user uploads a carrier's invoice, sees every difference from the agreed price, judges each one, and a second person approves or disputes it.

**Architecture:** A freight invoice is a third document type that belongs to no document set, so the existing Documents screens and endpoints never see it. Confirming the read fields writes an invoice record with shipment matches; a pure rules module turns those into flags; a small review state machine holds judgements, recommendation and decision.

**Tech Stack:** FastAPI, SQLAlchemy 2.1 (sync), Alembic, PostgreSQL 17 with row-level security, Next.js 16, pytest, Vitest, Playwright.

**Spec:** `docs/superpowers/specs/2026-12-25-freight-invoice-audit-design.md`

## Global Constraints

- No external AI or payment service. The reader is the mock; every freight screen showing read values carries the `Simulated reading` badge.
- Document type key: `freight_invoice`. Fields: invoice number\*, date\*, carrier name\*, currency\*, tax, total\*; per shipment: tracking number, your reference, billed weight + unit; charge lines: name\*, amount\*, `freight` or `surcharge`. No negative amounts.
- Tolerance default `1.00` in the invoice currency, changeable by an org admin. Weight tolerance 1% of chargeable weight. No currency conversion, no tax checking.
- Invoice states: `in_review` → `recommended` → `approved` | `disputed`. `approved` and `disputed` are frozen. Judgements: `valid`, `invalid`, `needs_info`.
- Permissions: `invoices:view|create|update|approve`. finance: view, create, update; org_admin: all; ops_manager: view; others none. Only members with access to all projects.
- The approver must not have corrected, confirmed, matched, judged or recommended the invoice. Uploading is allowed.
- A person-entered shipment cost is never changed by the system.
- Money is `Decimal`; JSON carries it as a string. Every new table has `organization_id`, forced RLS with policy `tenant_isolation`, and same-organization foreign keys.
- Commits carry no AI or co-author trailers. Run API tests and browser tests one at a time (they share `logistics_test`). Do not touch the `logistics` database or other projects' containers.

## Review Focus

1. Two shipments carry the same tracking number: no silent pick; the section is unmatched and says to choose (Task 2, Task 4).
2. Something changes between checking and approving (shipment repriced or deleted, the same charge arrives on another invoice): approving stale flags is refused until a recheck (Task 5).
3. Spelling variants of one charge ("FUEL SURCHARGE", "Fuel (14%)", "Fuel"), and one shipment split across two sections: still compared and summed as one (Task 2).
4. A trade document uploaded as a freight invoice, or a freight sample uploaded under Documents: it fails with a message saying where it belongs, and never becomes a half-record (Task 3).
5. A person saves the shipment's costs again after approval, resubmitting the recorded amount: it stays system-recorded, and an edited amount becomes theirs and is never overwritten (Task 6).

## Plan rulings

- A freight invoice is addressed by its document id everywhere (`/freight-invoices/{id}`), before and after confirming.
- Two versions: `version` (the document's, for edit, confirm, retry) and `review_version` (the invoice's, for match, recheck, judge, recommend, return, decide).
- Correcting a confirmed invoice returns the document to "needs review"; it is confirmed again, which rechecks. This is how documents already behave.
- Deleting needs `invoices:update`: the spec names no delete permission.
- Recheck does not bar the person from approving: it records no opinion.
- Only invoices not yet `disputed` count for "Already billed" and "Duplicate invoice".

## File Structure

```
apps/api/app/invoices/        new: models.py, schemas.py, rules.py (pure), matching.py,
                              service.py (files and records), review.py (state machine),
                              effects.py (costs, shipment view, CSV), router.py
apps/api/migrations/versions/0007_freight_invoices.py
apps/api/app/demo/freight.py  new: fixed card, shipments and seeded invoices
apps/web/src/app/(app)/invoices/page.tsx, invoices/[id]/page.tsx
apps/web/src/components/invoice-review.tsx, shipment-invoices.tsx
apps/web/e2e/invoices.spec.ts
```

---

### Task 1: Field type, tables, permissions, tolerance

**Files:**
- Modify: `app/documents/fields.py`, `app/documents/models.py`, `app/shipments/models.py`, `app/identity/permissions.py`, `app/identity/deps.py`, `app/identity/schemas.py`, `app/identity/service.py`, `app/all_models.py`
- Create: `app/invoices/__init__.py`, `app/invoices/models.py`, `migrations/versions/0007_freight_invoices.py`
- Test: `tests/test_document_fields.py`, `tests/test_rls_invoices.py`, `tests/test_permissions.py`, `tests/test_admin.py`

(All API paths are under `apps/api/`.)

**Interfaces:**
- Produces:
  - `fields.MODELS["freight_invoice"]` = `FreightData(invoice_number, invoice_date, carrier_name, currency, tax, total, shipments: list[BilledShipment], charges: list[Charge])`; `BilledShipment(id, tracking_number, reference, billed_weight: Weight, weight_unit)`; `Charge(id, shipment: Word  # a shipments row id, or None, name: Word, amount: Money, kind: Literal["freight","surcharge"])`
  - `Document.set_id: UUID | None`; check constraint: `set_id IS NULL` exactly when `doc_type` is `freight_invoice`
  - `ShipmentCost.source: str` (`'manual'` default, or `'invoice'`)
  - Models `FreightInvoice(id, document_id unique cascade, carrier_id, invoice_number, number_key, invoice_date, currency, tax: Decimal|None, total, status='in_review', version=1, run=0, recommendation, recommendation_note, recommended_by, recommended_at, returned_note, decided_by, decided_at, created_at)`; `FreightSection(invoice_id cascade, row_id, position, tracking_number, reference, billed_kg, shipment_id|None, manual: bool, problem: str|None)`; `FreightLine(invoice_id cascade, section_id|None cascade, row_id, position, name, charge_key, kind, amount)`; `FreightFlag(invoice_id cascade, run, kind, section_row, line_row, shipment_id, billed, expected, price_id, message, judgement, note, judged_by, judged_at)`; `FreightAction(invoice_id cascade, user_id, action, note, at)`
  - `permissions`: module `"invoices": ("view","create","update","approve")`
  - `deps.require_invoices(action: str) -> Callable[..., Context]`: `require(f"invoices:{action}")`, then 403 `forbidden` when `context.project_ids is not None`
  - `Me.all_projects: bool`; `OrganizationOut.freight_tolerance: str`, `OrganizationUpdateIn.freight_tolerance: Decimal | None` (ge 0, 2 decimals, max_digits 12), stored in `org.settings["freight_tolerance"]`, default `"1.00"`

- [ ] **Step 1: Write failing tests**
  - `test_freight_clean_and_missing`: `clean("freight_invoice", {"total": "-1", "charges": [{"id": "c1", "name": "Fuel", "amount": "5", "kind": "tax"}]})` blanks `total` and `kind`; `missing` lists `invoice_number, invoice_date, carrier_name, currency, total, charges.c1.kind` and does not list `tax` or `shipments`; with `charges: []` it lists `charges`.
  - `test_rls_invoices.py` (pattern of `test_rls_pricing.py`): for each of the five tables, organization B reads zero rows of A's and cannot insert a row with A's id.
  - `test_invoice_permissions`: the role templates hold exactly the Global Constraints' sets; `require_invoices("view")` refuses a finance member limited to one project with 403, and `GET /auth/me` returns `all_projects: false` for them.
  - `test_freight_tolerance_setting`: default `"1.00"`; org admin sets `"2.50"` and reads it back; `"-1"` is 422.
- [ ] **Step 2: Run them.** `cd apps/api && uv run pytest tests/test_document_fields.py tests/test_rls_invoices.py tests/test_permissions.py tests/test_admin.py -q` → FAIL (unknown type, missing module, unknown permission).
- [ ] **Step 3: Implement.** The `charges` rows are the only mandatory rows (`name, amount, kind`). Migration 0007: nullable `set_id` plus the check; `shipment_costs.source`; the five tables with grants to `logistics_app` (nothing for the worker); backfill the new permissions onto existing roles by `template_key`, lifting and restoring FORCE on `roles` and `role_permissions` as 0005 does for `organizations`; downgrade removes freight documents, the permissions and the columns.
- [ ] **Step 4: Run the same tests, then** `uv run alembic downgrade 0006 && uv run alembic upgrade head` **against the test database** (the URL `tests/conftest.py` uses). Expected: PASS, both migrations clean.
- [ ] **Step 5: Commit** `feat(api): freight invoice tables, fields and permissions`

### Task 2: Checking rules (pure)

**Files:** Create `app/invoices/rules.py`, `tests/test_invoice_rules.py`

**Interfaces:**
- Produces (frozen dataclasses, no database):
  - `charge_key(name: str) -> str`
  - `PriceFacts(id, currency, chargeable_kg: Decimal, lines: list[tuple[str, str, Decimal]]  # code, label, amount, card_surcharges: list[tuple[str, bool]]  # name, always)`
  - `ShipmentFacts(id, reference, carrier_id, cancelled: bool, price: PriceFacts | None)`; `price` is None when none is saved or it is superseded
  - `Line(row, name, kind, amount)`; `Section(row, shipment: ShipmentFacts | None, ambiguous: bool, billed_kg: Decimal | None, lines: list[Line])`
  - `Invoice(carrier_id, currency, tax: Decimal | None, total: Decimal, sections: list[Section], loose: list[Line])`
  - `Others(duplicate: bool, billed: dict[tuple[UUID, str], str])`: (shipment id, `'freight'` or charge key) → the other invoice's number
  - `Finding(kind, section_row: str|None, line_row: str|None, shipment_id: UUID|None, billed: Decimal|None, expected: Decimal|None, price_id: UUID|None, message: str)`
  - `check(invoice: Invoice, others: Others, tolerance: Decimal) -> list[Finding]`, in a stable order
  - Kinds: `duplicate_invoice, repeated_line, already_billed, no_shipment, wrong_carrier, cancelled, freight_above, weight_above, surcharge_above, surcharge_unknown, surcharge_confirm, not_tied, total_mismatch, cant_check`

- [ ] **Step 1: Write failing tests**, one per behaviour, each asserting kind, billed and expected:
  - `test_charge_key`: `"FUEL SURCHARGE"`, `"Fuel (14%)"`, `"fuel"` → `"fuel"`.
  - `test_clean_invoice_has_no_findings`.
  - `test_freight_tolerance_edge`: expected 100.00, tolerance 1.00: billed 101.00 → nothing; 101.01 → `freight_above` (101.01, 100.00). Billed 50.00 → nothing.
  - `test_weight_over_one_percent`: chargeable 100 kg: 101 → nothing; 101.001 → `weight_above`.
  - `test_surcharge_above`, `test_surcharge_not_on_card`, `test_conditional_surcharge_asks_to_confirm` (card `("Remote area", False)`, billed → `surcharge_confirm`).
  - `test_split_sections_are_summed`: one shipment in two sections, freight 60 + 60 against 100 → one `freight_above` (120, 100).
  - `test_repeated_line`: same shipment, key and amount twice → `repeated_line` naming the second row.
  - `test_already_billed`, `test_duplicate_invoice`.
  - `test_unmatched_and_ambiguous`: both `no_shipment`; the ambiguous message contains "More than one shipment".
  - `test_wrong_carrier_and_cancelled` (price checks still run).
  - `test_cant_check`: no price, and currency differs → `cant_check` once per shipment, no amount findings; `already_billed` still applies.
  - `test_not_tied`, and `test_total_mismatch`: lines 100 + tax 18 vs total 119.00 → nothing; 119.01 → finding; total below by the same also flags.
- [ ] **Step 2: Run** `uv run pytest tests/test_invoice_rules.py -q` → FAIL (no module).
- [ ] **Step 3: Implement.** `charge_key`: drop parenthesised text, casefold, punctuation to spaces, drop the words `surcharge`/`surcharges`, collapse spaces. Amount comparisons group by shipment across sections; lines of kind `freight` compare with the price's `freight` line whatever their name. Messages are fixed templates carrying the currency and both amounts.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(api): freight invoice checking rules`

### Task 3: Upload, reading, correcting

**Files:**
- Modify: `app/documents/service.py`, `app/documents/worker.py`, `app/documents/extraction.py`, `app/documents/samples.py`, `app/main.py`
- Create: `app/invoices/schemas.py`, `app/invoices/service.py`, `app/invoices/router.py`, `tests/invoice_helpers.py`, `tests/test_invoice_files.py`
- Generated: `samples/documents/freight-*.pdf`

**Interfaces:**
- Consumes: Task 1 models and `require_invoices`.
- Produces:
  - `documents.service.read_parts(context, document) -> dict` (keys `data, confidence, pages, checked, missing, unchecked, changes`), `apply_edit(context, document, body: EditIn) -> None`, `requeue(context, document) -> None`: the cores of `detail`, `edit`, `retry`, which keep behaving as now
  - `invoices.service.load(context, id, *, lock=False) -> Document` (freight only, else 404), `detail(context, id) -> InvoiceDetail`, `upload(context, filename, content) -> InvoiceUploadOut(id, duplicate)`
  - Endpoints: `POST /freight-invoices` (create, 201), `GET /freight-invoices/{id}` and `/{id}/file` (view), `PATCH /{id}` (`EditIn`), `POST /{id}/manual` and `/{id}/retry` (`VersionIn`), `DELETE /{id}` (all update)
  - `InvoiceDetail`: id, filename, content_type, status, version, review_version|None, data, confidence, pages, checked, missing, unchecked, changes, error, `simulated: true`
  - Samples `freight-invoice-clean.pdf`, `freight-invoice-problems.pdf`, using the fixed values below
  - `invoice_helpers.priced_shipment(ctx, **overrides) -> dict`, `freight_uploaded(ctx, sample, monkeypatched data=None) -> str` (uploads, runs the worker, returns id). Tests needing other amounts register a sample with `monkeypatch.setitem(samples.SAMPLES, ...)` and clear `extraction._known.cache_clear()`

Fixed demo values, shared with Task 7: carrier "Northwind Test Carrier" (code `NTC`); card IN→NL, USD, 5.00/kg, minimum 50.00, surcharges Fuel 10% always and "Remote area" fixed 25.00 not always; every demo shipment 100 kg in one package, so expected freight 500.00, fuel 50.00.

Sample contents (USD, carrier named as above):
- `freight-invoice-clean.pdf`: tracking `NTC000000001`, 100 kg, freight 500.00, "Fuel surcharge" 50.00; tax 99.00, total 649.00.
- `freight-invoice-problems.pdf`: tracking `NTC000000002`, 120 kg, freight 600.00, "Fuel" 50.00, "Congestion" 40.00, "Remote area" 25.00; loose "Handling" 15.00; tax 0.00, total 800.00.

- [ ] **Step 1: Write failing tests**
  - `test_upload_is_read_as_freight_invoice`: after the worker, status `needs_review`, `data["total"]` set, `simulated` true.
  - `test_freight_files_are_invisible_to_documents`: `GET /documents` omits it; `GET`, `PATCH` and `DELETE /documents/{id}` are 404; `/freight-invoices/{trade id}` is 404.
  - `test_wrong_family_fails_with_directions`: a trade sample uploaded here fails with "not a freight invoice"; a freight sample uploaded to Documents fails with "Upload it under Freight invoices"; neither retries.
  - `test_same_file_twice_is_reported`: second upload `duplicate: true`.
  - `test_failed_file_entered_by_hand_and_edit_and_retry`.
  - `test_access`: viewer 403; finance limited to a project 403; another organization 404.
  - `test_delete_removes_stored_file`.
- [ ] **Step 2: Run** `uv run pytest tests/test_invoice_files.py -q` → FAIL (404 route).
- [ ] **Step 3: Implement.** Upload sets `set_id=None, doc_type="freight_invoice"`; size, name, type, malware scan and audit as `documents.upload`; duplicates searched among the organization's freight files. Worker `_save` fails the job when `(document.set_id is None) != (result.doc_type == "freight_invoice")`. Extend `samples._lines` for the new rows and run `uv run python -m app.documents.samples`.
- [ ] **Step 4: Run** the new file plus `tests/test_documents_upload.py tests/test_documents_review.py tests/test_worker.py` → PASS.
- [ ] **Step 5: Commit** `feat(api): upload and read freight invoices`

### Task 4: Confirm, match, check, recheck

**Files:** Create `app/invoices/matching.py`, `tests/test_invoice_checks.py`; modify `app/invoices/service.py`, `router.py`, `schemas.py`

**Interfaces:**
- Consumes: `rules.check`, Task 3 `load`/`detail`.
- Produces:
  - `matching.carrier_for(context, name: str) -> Carrier | None` (name or code, ignoring case); `matching.find(context, carrier_id, tracking_number, reference) -> tuple[Shipment | None, bool  # ambiguous]`
  - `service.findings(context, invoice) -> list[rules.Finding]` (computes, stores nothing); `service.run_checks(context, invoice) -> None` (locks the carrier row, stores flags as run `invoice.run + 1`, copies judgement, note, judged_by/at onto flags equal in every `Finding` field)
  - `POST /{id}/confirm {version, carrier_id?}`, `POST /{id}/sections/{row}/match {review_version, shipment_id | null}`, `POST /{id}/recheck {review_version}` (all update)
  - `InvoiceDetail` gains `carrier`, `total`, `currency`, `tax`, `sections[{row, tracking_number, reference, shipment{id, reference}|null, billed, expected, difference, lines[{row,name,kind,amount}]}]`, `loose[...]`, `flags[{id, kind, section_row, line_row, billed, expected, message, judgement, note, judged_by}]`

- [ ] **Step 1: Write failing tests**
  - `test_confirm_clean_invoice_has_no_flags` and `test_problem_invoice_flags` (the exact kind set of the problems sample).
  - `test_confirm_needs_complete_fields` (409) and `test_unknown_carrier_must_be_chosen` (422 `carrier_required`, then succeeds with `carrier_id`).
  - `test_matching_order`: tracking within the carrier beats reference; another carrier's shipment matches with `wrong_carrier`; a deleted one never matches; two with one tracking number → unmatched, `no_shipment`.
  - `test_manual_match_reruns_and_survives_reconfirm`; choosing a shipment outside the organization is 404.
  - `test_correction_returns_to_review_and_judgement_carries`: judge (set directly in the database) survives a recheck for an identical flag and not for a changed amount; earlier runs remain.
  - `test_superseded_price_cannot_be_checked`.
  - `test_already_billed_across_invoices`.
- [ ] **Step 2: Run** `uv run pytest tests/test_invoice_checks.py -q` → FAIL.
- [ ] **Step 3: Implement.** Confirm requires `needs_review` with nothing missing or unchecked, sets the document confirmed, creates or updates the invoice (status `in_review`, recommendation cleared), rebuilds sections and lines, keeps a manual match while that row's tracking number and reference are unchanged, records the action, runs checks. A charge whose `shipment` names no section row is loose. Billed kg converts lb with `pricing.rules.LB_KG`. The `PATCH` from Task 3 now also sets an existing invoice back to `in_review` and bumps its `version`. Shipment queries start from `shipments.repository.visible`.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(api): match and check freight invoices`

### Task 5: Review and approval

**Files:** Create `app/invoices/review.py`, `tests/test_invoice_review.py`; modify `router.py`, `schemas.py`, `service.py`

**Interfaces:**
- Consumes: `service.findings`, `service.run_checks`.
- Produces:
  - `POST /{id}/flags/{flag_id} {review_version, judgement, note?}`, `POST /{id}/recommend {review_version, action: "approve"|"dispute", note?}` (update); `POST /{id}/return {review_version, note}`, `POST /{id}/decide {review_version}` (approve; confirms the recommendation)
  - `InvoiceDetail` gains `recommendation, recommendation_note, recommended_by, returned_note, decided_by, decided_at, can_decide: bool, dispute_summary: str | None` (when disputed: invoice number, carrier, one line per valid flag with its note, the recommendation note)
  - `review.on_approved(context, invoice) -> None`: empty here, filled by Task 6

- [ ] **Step 1: Write failing tests**
  - `test_recommend_needs_every_flag_judged` (409).
  - `test_recommend_rules`: approve with a `needs_info` flag 409; approve with a `valid` flag and no note 422; dispute with neither valid flag nor note 422; approve with no flags and no note succeeds.
  - `test_approver_must_be_someone_else`: parametrised over corrected, confirmed, matched, judged, recommended → 403 `same_person`; the uploader alone may decide.
  - `test_decide_confirms_recommendation` (both outcomes) and `test_return_goes_back_with_note`.
  - `test_frozen_after_decision`: edit, confirm, match, recheck, judge, delete all 409 `frozen`.
  - `test_stale_checks_block_approval`: after recommending, reprice the shipment (separately: delete it; confirm another invoice billing the same charge) → decide is 409 `checks_changed`; recheck returns it to `in_review`.
  - `test_wrong_review_version_409`; `test_unconfirmed_after_correction_blocks_review` (409 `not_ready`); `test_each_step_is_audited`.
- [ ] **Step 2: Run** `uv run pytest tests/test_invoice_review.py -q` → FAIL.
- [ ] **Step 3: Implement.** Lock document then invoice. "Barred" = users in `DocumentChange.changed_by` for the document plus `FreightAction` rows with action `confirmed, matched, judged, recommended`. Judging or rechecking a `recommended` invoice returns it to `in_review`. `decide` with recommendation approve first compares `findings()` with the current run and refuses on any difference; a dispute needs no comparison.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(api): review and approve freight invoices`

### Task 6: Effects, list and export

**Files:** Create `app/invoices/effects.py`, `tests/test_invoice_effects.py`; modify `review.py`, `router.py`, `app/shipments/service.py` (`set_costs`)

**Interfaces:**
- Produces:
  - `effects.record_actual(context, invoice) -> None` (called by `review.on_approved`)
  - `GET /freight-invoices?status=&carrier_id=&page=` → `Page[InvoiceRow(id, filename, invoice_number, carrier_name, total, currency, status, flag_count, uploaded_at)]`; `status` is the file's state until confirmed, then the invoice's
  - `GET /freight-invoices/export.csv` (same filters): one row per current flag: invoice number, carrier, invoice status, shipment reference, flag, billed, expected, currency, judgement, note
  - `GET /shipments/{shipment_id}/invoices` (`require_invoices("view")`) → `[{id, invoice_number, status, amount, currency}]`

- [ ] **Step 1: Write failing tests**
  - `test_approval_records_actual_without_tax`; `test_second_approved_invoice_adds`; `test_disputed_records_nothing`; `test_loose_charges_not_recorded`.
  - `test_person_entered_actual_is_kept`.
  - `test_resaving_costs_keeps_invoice_source`: after approval, `set_costs` with the same amount, then a further approval → sum updates. With an edited amount, then a further approval → the edited amount stays.
  - `test_list_filters_and_flag_count`; `test_export_escapes_formulas` (note `=1+1` is neutralised); `test_shipment_invoices_and_access` (hidden shipment 404, project-limited 403).
- [ ] **Step 2: Run** `uv run pytest tests/test_invoice_effects.py -q` → FAIL.
- [ ] **Step 3: Implement.** The recorded amount is recomputed as the sum of section lines over all approved invoices for that shipment and currency; written only when no `actual` row exists or the existing one has source `invoice`. `set_costs` keeps source `invoice` for a submitted row equal to an existing one in kind, currency and amount. CSV via `importexport.csv_io.write_csv`/`safe_cell`. Declare `export.csv` before `/{id}`.
- [ ] **Step 4: Run** this file plus `tests/test_shipments.py tests/test_shipment_price.py` → PASS.
- [ ] **Step 5: Commit** `feat(api): invoice list, export and recorded costs`

### Task 7: Demo data

**Files:** Create `app/demo/freight.py`; modify `app/demo/seed.py`, `app/demo/router.py`, `app/demo/documents.py`, `app/documents/samples.py`; test `tests/test_seed.py`

**Interfaces:**
- Produces: `demo.freight.seed(db, org_id) -> None` (Northwind only; idempotent), `demo.freight.clear(db, org_id) -> list[str]` (storage keys)
- Fixed carrier, card and values from Task 3; shipments with tracking numbers `NTC000000001` upward, priced with `pricing.service.reprice`. Two of them are billed only by the uploadable samples; four unuploadable seed samples (`seed-freight-*.pdf`) bill the others.

- [ ] **Step 1: Write failing tests**
  - `test_seeded_invoices_cover_every_state_and_flag`: states `in_review, recommended, approved, disputed` present; the union of flag kinds is all 14.
  - `test_samples_behave_after_reset`: reset demo data twice; upload and confirm `freight-invoice-clean.pdf` → no flags; `freight-invoice-problems.pdf` → `freight_above, weight_above, surcharge_unknown, surcharge_confirm, not_tied, total_mismatch`.
  - `test_seed_is_idempotent_and_contoso_has_none`; `test_seeded_approval_records_actual`.
- [ ] **Step 2: Run** `uv run pytest tests/test_seed.py -q` → FAIL.
- [ ] **Step 3: Implement.** Reset and seed order: freight cleared before documents and logistics, seeded after both. Records are built through `invoices.service`/`review` with finance@northwind.example recommending and admin@northwind.example deciding, so demo data obeys the same rules. Regenerate the PDFs.
- [ ] **Step 4: Run** `tests/test_seed.py tests/test_invoice_files.py tests/test_invoice_checks.py` → PASS.
- [ ] **Step 5: Commit** `feat(api): demo freight invoices`

### Task 8: Web screens

**Files:**
- Create: the pages and components in File Structure, `apps/web/src/components/invoice-review.test.tsx`
- Modify: `apps/web/src/components/app-shell.tsx`, `document-form.tsx`, `apps/web/src/lib/document-fields.ts`, `shipments/[id]/page.tsx`, `admin/organization/page.tsx`, `apps/web/openapi.json` and generated types

**Interfaces:**
- Consumes: the endpoints of Tasks 3–6, `Me.all_projects`.
- Produces: routes `/invoices`, `/invoices/{id}`; nav item "Freight invoices" shown when `can("invoices:view") && me.all_projects`; `DocumentForm` takes `base: string` (default `/documents`); `FieldDef.optionsFrom?: "shipments"` renders a select of that invoice's shipment rows ("Shipment 1 …", "None").

- [ ] **Step 1: Regenerate types** (`cd apps/api && uv run python -c "import json; from app.main import app; print(json.dumps(app.openapi()))" > ../web/openapi.json && cd ../web && pnpm gen:api`).
- [ ] **Step 2: Write failing component tests**: `shows billed, expected and difference per shipment`; `recommend is disabled until every flag is judged`; `approver who worked on it sees why they cannot decide` (`can_decide: false`); `frozen invoice has no editing controls`; `charge row offers the shipment sections`.
- [ ] **Step 3: Run** `cd apps/web && pnpm test` → FAIL.
- [ ] **Step 4: Implement.** Read the relevant `node_modules/next/dist/docs/` pages for anything unfamiliar. List: upload control, status and carrier filters, flag count, CSV link, paging. Review page: header with number, carrier, total, status, flag count and `Simulated reading`; before confirming, the file preview beside `DocumentForm` with a carrier select; after, per-shipment figures, flags with three judgement buttons and a note, "Choose shipment" for unmatched, Recheck, Recommend, Approve/Send back, dispute summary with Copy and Download, and "Correct the figures" opening the form. Shipment page: invoices panel. Organization page: tolerance field.
- [ ] **Step 5: Run** `pnpm test && pnpm lint && pnpm typecheck` → PASS.
- [ ] **Step 6: Commit** `feat(web): freight invoice screens`

### Task 9: Browser test, docs, full verification

**Files:** Create `apps/web/e2e/invoices.spec.ts`; modify `README.md`

- [ ] **Step 1: Write the browser test** `finance checks an invoice and an admin decides`: finance uploads `freight-invoice-problems.pdf`, confirms, sees the flags, judges each, recommends dispute, has no decide button; admin signs in, confirms, sees "Disputed" and the summary.
- [ ] **Step 2: Run** `cd apps/web && pnpm e2e invoices.spec.ts`. Expected: PASS; a failure is a bug to debug in Tasks 3–8, not to work around.
- [ ] **Step 3: README:** freight invoices, who may do what, tolerance, the two sample files, the simulated reader, what is not checked.
- [ ] **Step 4: Verify all, one at a time:** `uv run pytest -q`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy app`, then in `apps/web` `pnpm test`, `pnpm lint`, `pnpm typecheck`, `pnpm e2e`. Expected: all clean.
- [ ] **Step 5: Commit** `test: freight invoice checking end to end; docs`
