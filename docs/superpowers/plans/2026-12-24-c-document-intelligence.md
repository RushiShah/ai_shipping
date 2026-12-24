# Document Intelligence Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Upload a commercial invoice and packing list, review what was read, see where they disagree, and create a shipment from them.

**Architecture:** A new `app/documents/` module in the API. A separate worker process reads a PostgreSQL job queue as the restricted role `logistics_worker`. Storage, scanning and extraction sit behind small interfaces with local or mock implementations.

**Tech Stack:** FastAPI, SQLAlchemy 2, Alembic, PostgreSQL 17, pytest; Next.js 16, Vitest, Playwright. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-12-24-document-intelligence-design.md`

## Global Constraints

- Every tenant table: `organization_id`, composite same-organization foreign keys, `ENABLE` and `FORCE ROW LEVEL SECURITY` with the `tenant_isolation` policy.
- Every document query is scoped by organization and by the caller's projects. Out of scope reads as 404.
- Permissions: `documents:view|create|update|delete`, assigned to role templates as in spec §10.
- Files: PDF, PNG, JPG; 10 MB (10 × 1024 × 1024 bytes) each; 5 files per upload.
- Low confidence is below `0.80`. Three attempts; waits `10` and `60` seconds; stale lock after `5` minutes.
- Status values: `queued`, `processing`, `needs_review`, `confirmed`, `failed`. Types: `commercial_invoice`, `packing_list`.
- Results are labelled "Simulated reading". Extractor output is validated like user input.
- Errors use the existing `{"error": {"code", "message"}}` shape; edits send `version` and conflict with `version_conflict`.
- Tests first, watched failing. Commits carry no AI or co-author trailers. Work on `feat/documents`.
- Next.js 16.5 differs from older versions: read `node_modules/next/dist/docs/` before using an unfamiliar feature.

## Plan rulings (details the spec did not settle)

- Each upload request carries one file; the screen sends up to 5 in turn.
- A link to an existing shipment can be removed again. A link made by creating a shipment cannot.
- An extracted value that fails validation is blanked; the raw extraction is kept.

## Review Focus

- A file over 10 MB sent through the web app: refused with a clear message, never stored cut short.
- "Create shipment" pressed twice, or by two people: exactly one shipment.
- The linked shipment is deleted: the set counts as unlinked and nothing errors.
- The worker dies mid-read, or the document is deleted while being read: no stuck or half-saved state.
- Filenames with unicode, path characters or great length: stored, shown and downloaded safely.

## File Structure

```text
apps/api/app/documents/
  models.py      tables
  files.py       signature check, safe filename, Storage, Scanner
  fields.py      InvoiceData, PackingListData, missing/unchecked rules
  checks.py      pure comparisons
  samples.py     generates the sample files
  extraction.py  Extractor interface and mock
  worker.py      claim and process jobs
  service.py     upload, review, sets, shipment creation
  schemas.py     request and response models
  router.py      endpoints
apps/api/app/limits.py                     request body limit
apps/api/app/devserver.py                  API and worker together
apps/api/migrations/versions/0003_documents.py
apps/web/src/app/(app)/documents/          list, [id] review, sets/[id], sets/[id]/create
apps/web/src/components/cargo-fields.tsx   rows shared by two forms
samples/documents/                         generated sample files
```

---

### Task 1: Tables, worker role and permissions

**Files:**
- Create: `app/documents/{__init__,models}.py`, `migrations/versions/0003_documents.py`
- Modify: `app/identity/permissions.py`, `app/config.py`, `docker/initdb/01-roles.sql`, `.github/workflows/ci.yml` (only if it creates roles itself)
- Test: `apps/api/tests/test_rls_documents.py`, `test_permissions.py`

**Interfaces — Produces:**
- Models: `DocumentSet(project_id, shipment_id, link_kind 'created'|'attached'|None, created_by, created_at)`; `Document(set_id, filename, content_type, size_bytes, sha256, storage_key, status, doc_type, error, data JSONB, checked JSONB, version, uploaded_by, uploaded_at, confirmed_by, confirmed_at)`; `DocumentExtraction(document_id, attempt, extractor, doc_type, data, confidence, pages, created_at)`; `DocumentChange(document_id, path, old, new, changed_by, changed_at)`; `DocumentJob(document_id unique, attempts, run_after, locked_at)`.
- `settings.worker_database_url` (default `postgresql+psycopg://logistics_worker:worker_dev@127.0.0.1:5433/logistics`), `settings.document_storage_dir` (default `<repo>/var/documents`), `settings.document_retry_delays: list[int] = [10, 60]`. Add `var/` to `.gitignore`.

Migration notes:
- `DocumentSet.shipment_id` uses `ON DELETE SET NULL (shipment_id)`, so the organization column is not nulled.
- `logistics_worker` needs `USAGE` on schema public (grant in the migration), `SELECT, UPDATE` on documents, `SELECT` on sets, `SELECT, INSERT` on extractions, `SELECT, UPDATE, DELETE` on jobs. Extra policy: `CREATE POLICY worker_queue ON document_jobs TO logistics_worker USING (true) WITH CHECK (true)`.
- Add the new permissions to existing template roles. The owner is subject to forced RLS, so lift `FORCE` on `roles` and `role_permissions` for the insert and restore it.

- [ ] **Step 1: Write failing tests**

```python
def test_documents_are_invisible_without_the_organization_context(two_orgs): ...
    # one set + document in org A: a session with org B context, and one with none, select 0 rows
def test_a_document_cannot_join_another_organizations_set(two_orgs): ...   # IntegrityError
def test_the_worker_sees_jobs_but_no_documents_until_it_sets_a_context(two_orgs): ...
    # worker engine: jobs count == 1, documents == 0; after set_context(org A) documents == 1
def test_the_worker_cannot_read_users_or_shipments(): ...                   # ProgrammingError
def test_document_permissions_match_the_design():
    assert perms("operator") == {"documents:view", "documents:create", "documents:update"}
    assert perms("compliance") == perms("operator")
    assert perms("finance") == perms("viewer") == {"documents:view"}
    assert perms("ops_manager") == perms("org_admin") == {view, create, update, delete}
def test_upgrading_gives_existing_organizations_the_new_permissions(): ...
    # downgrade to 0002, create an org, delete its documents:* rows, upgrade head, assert restored
    # and `relforcerowsecurity` is true again for roles and role_permissions
```
`clean_db` must also truncate the new tables through the organizations cascade.

- [ ] **Step 2: Run** `uv run pytest tests/test_rls_documents.py tests/test_permissions.py` — Expected: FAIL (no `app.documents`).
- [ ] **Step 3: Add the role to the local database**, without losing data:
  `docker compose exec postgres psql -U postgres -c "CREATE ROLE logistics_worker LOGIN PASSWORD 'worker_dev' NOSUPERUSER NOBYPASSRLS"`; add the same line to `01-roles.sql`.
- [ ] **Step 4: Implement models, migration, permissions and settings.** The migration raises a message naming that command if the role is missing.
- [ ] **Step 5: Run** `uv run pytest` — Expected: all pass. **Commit** `feat(api): document tables, worker role and permissions`.

---

### Task 2: Upload, files and the document list

**Files:**
- Create: `app/documents/{files,schemas,service,router}.py`, `app/limits.py`
- Modify: `app/main.py`
- Test: `tests/test_documents_upload.py`, `tests/document_helpers.py`; set `DOCUMENT_STORAGE_DIR` to a temp dir in `conftest.py`

**Interfaces — Produces:**
- `files.sniff(content: bytes, filename: str) -> str` (content type; raises `AppError(415, "unsupported_file", …)`), `files.safe_name(filename: str) -> str` (base name, no control characters, at most 200), `files.save(org_id, content) -> str` (key), `files.read(key) -> bytes`, `files.remove(key)`, `files.scan(content) -> bool`.
- `limits.BodyLimit(app, path: str, max_bytes: int)`: pure ASGI. Buffers up to the cap and replays; over it, 413 `file_too_large`. Register for `POST /api/v1/documents` with 10 MB + 64 KB.
- `service.load(context, document_id, *, lock=False) -> Document`, `service.load_set(context, set_id, *, lock=False) -> DocumentSet`, `service.visible_sets(context) -> Select`.
- `POST /documents` (multipart `file`, plus `project_id` or `set_id`) → 201 `{document: DocumentSummary, set_id, duplicate: bool}`
- `GET /documents?status&doc_type&project_id` → `Page[DocumentSummary]`; `GET /documents/{id}` → `DocumentDetail`; `GET /documents/{id}/file`; `DELETE /documents/{id}` → 204.

- [ ] **Step 1: Write failing tests**

```python
def test_upload_creates_a_set_a_queued_document_and_a_job(ctx): ...       # status "queued"
def test_a_second_file_joins_the_same_set(ctx): ...
def test_wrong_signature_and_wrong_extension_are_refused(ctx): ...        # 415 unsupported_file
def test_a_file_over_10_mb_is_refused(ctx): ...                           # 413, nothing on disk
def test_a_chunked_body_over_the_limit_is_refused_too(ctx): ...           # generator body
def test_exactly_10_mb_is_accepted(ctx): ...
def test_an_infected_file_is_not_stored_and_the_attempt_is_audited(ctx): ...  # 422 file_rejected
def test_odd_filenames_are_cleaned_and_never_used_as_paths(ctx): ...
    # "../../etc/x.pdf" -> "x.pdf"; "инвойс 1.pdf" kept; 400-char name cut to 200; download header encodes it
def test_the_same_file_twice_in_a_project_is_flagged_but_allowed(ctx): ... # duplicate is True
def test_download_returns_the_bytes_with_safe_headers(ctx): ...
    # nosniff, inline disposition, frame-ancestors 'self', no-store
def test_other_organizations_and_other_projects_get_404(ctx): ...         # get, file, delete, upload into set
def test_viewer_can_read_but_not_upload_or_delete(ctx): ...               # 403
def test_delete_removes_the_file_but_not_after_a_shipment_is_linked(ctx): ...  # 409 set_linked
```
Build the infected payload by joining pieces of the EICAR string, in the scanner and the test alike, so antivirus software does not quarantine the source files.

- [ ] **Step 2: Run** `uv run pytest tests/test_documents_upload.py` — Expected: FAIL with 404 on `/documents`.
- [ ] **Step 3: Implement.** Write the file before committing and remove it if the commit fails; on delete, commit first. A link to a soft-deleted shipment counts as no link. Audit upload, rejection and delete.
- [ ] **Step 4: Run** `uv run pytest` — Expected: all pass. **Commit** `feat(api): upload and serve documents`.

---

### Task 3: Fields and checks (pure logic)

**Files:**
- Create: `app/documents/{fields,checks}.py`
- Test: `tests/test_document_fields.py`, `test_document_checks.py`

**Interfaces — Produces:**
- `fields.InvoiceData`, `fields.PackingListData`: every spec §4 field, all optional, typed with `app.types`; rows are `items[]` / `packages[]`, each with a stable `id: str`; at most 500 rows.
  Names — invoice: `invoice_number, invoice_date, seller_name, seller_address, seller_city, seller_country, buyer_name, buyer_address, buyer_city, buyer_country, currency, total_value, gross_weight, weight_unit, items[{id, description, quantity, unit_price, country_of_origin}]`. Packing list: `packing_list_number, packing_date, invoice_reference, shipper_name, consignee_name, gross_weight, net_weight, weight_unit, items[{id, description, quantity}], packages[{id, identifier, count, weight, weight_unit, length, width, height, dimension_unit}]`.
- `fields.MODELS: dict[str, type]`; `fields.clean(doc_type, raw: dict) -> dict` (drops invalid and unknown values, JSON-safe).
- `fields.missing(doc_type, data) -> list[str]`, paths such as `"invoice_number"`, `"items"`, `"items.<id>.quantity"`.
- `fields.unchecked(data, confidence: dict[str, float], checked: list[str], original: dict) -> list[str]`: paths below 0.80, not ticked, and unchanged from the extraction.
- `checks.compare(invoice: dict | None, packing: dict | None, shipment: ShipmentFacts | None) -> list[Difference]`, `Difference(check, field, left_label, left_value: str, right_label, right_value: str, reason)`, `ShipmentFacts(consignee, shipper, quantity, weight_kg)`.

- [ ] **Step 1: Write failing tests**

```python
def test_a_matching_pair_has_no_differences()
def test_each_rule_in_the_design_table_flags_its_case()   # parametrized: one case per row of spec §5
def test_names_ignore_case_spacing_and_punctuation()      # "ACME  Trading, LLC." == "acme trading llc"
def test_weights_convert_units_and_allow_one_percent()    # 100 kg vs 220.462 lb: none; 100 vs 101.5 kg: flagged
def test_package_weights_are_count_times_weight()
def test_absent_values_skip_their_check()
def test_mandatory_fields_and_rows_are_reported_missing()
def test_clean_blanks_invalid_values_and_keeps_the_rest() # currency "rupees" -> None, quantity -1 -> None
def test_low_confidence_clears_when_edited_or_ticked()
```
- [ ] **Step 2: Run** — Expected: FAIL (modules missing). **Step 3: Implement.** Decimal arithmetic only. **Step 4: Run** `uv run pytest` — Expected: pass. **Commit** `feat(api): document fields and cross-checks`.

---

### Task 4: Samples, mock extractor and worker

**Files:**
- Create: `app/documents/{samples,extraction,worker}.py`, `app/devserver.py`, `samples/documents/*.pdf`
- Modify: `.gitattributes` (add `*.pdf binary`, `*.png binary`, `*.jpg binary`; without it line-ending conversion changes the hashes)
- Test: `tests/test_worker.py`

**Interfaces — Produces:**
- `samples.SAMPLES: dict[str, Sample]` keyed by filename: `matching-invoice.pdf`, `matching-packing-list.pdf`, `differences-invoice.pdf`, `differences-packing-list.pdf`, `low-confidence-invoice.pdf`, `missing-field-invoice.pdf`, `flaky-invoice.pdf`, `always-fails.pdf`. `samples.build(name) -> bytes` is a deterministic, readable one-page PDF. `python -m app.documents.samples` writes the files.
- `extraction.Extractor.extract(content: bytes, attempt: int) -> Extraction(doc_type, data, confidence, pages)`; raises `Unreadable` (permanent) or any other error (temporary). `extraction.MockExtractor` matches by SHA-256.
- `worker.process_one(now: datetime | None = None) -> bool`; `python -m app.documents.worker` loops, sleeping 1 s when idle. `python -m app.devserver --port N` runs the worker as a child process beside uvicorn and stops it on exit.

Rules: claim with `FOR UPDATE SKIP LOCKED`, commit the claim (`processing`, attempts + 1), then extract. Save only if the job still exists with the same attempt number; extraction, document and job change in one transaction. `Unreadable` fails at once with "The simulated reader only understands the sample files". Temporary errors wait per `settings.document_retry_delays`, returning the document to `queued`; after 3 attempts, `failed`. Log exceptions, never file contents.

- [ ] **Step 1: Write failing tests** (call `process_one` with a given `now`)

```python
def test_committed_samples_match_the_generator()
def test_a_sample_is_read_into_reviewable_data(ctx)        # needs_review, doc_type, data, one extraction, no job
def test_an_unknown_file_fails_at_once_with_the_reason(ctx)
def test_a_temporary_failure_waits_10s_then_succeeds(ctx)  # not claimed at +9s; claimed at +10s
def test_three_failures_end_in_failed(ctx)                 # waits 10 then 60
def test_a_stale_lock_is_taken_back_and_counted(ctx)       # not at +4 min, yes at +6 min
def test_deleting_a_document_mid_read_leaves_nothing_behind(ctx)   # delete inside a stub extractor
def test_a_slow_worker_cannot_overwrite_a_newer_attempt(ctx)
def test_a_missing_stored_file_fails_cleanly(ctx)
```
- [ ] **Step 2: Run** `uv run pytest tests/test_worker.py` — Expected: FAIL. **Step 3: Implement**, then run `uv run python -m app.documents.samples`. **Step 4: Run** `uv run pytest` — Expected: pass. **Commit** `feat(api): background reading with a simulated extractor`.

---

### Task 5: Review and confirm

**Files:**
- Modify: `app/documents/{service,router,schemas}.py`
- Test: `tests/test_documents_review.py`

**Interfaces — Produces:**
- `DocumentDetail` = summary + `set_id, version, data, confidence, pages, checked, missing, unchecked, changes[{path, old, new, by, at}], error, simulated: true`.
- `PATCH /documents/{id}` `{version, data, checked}`; `POST /documents/{id}/confirm` `{version}`; `POST /documents/{id}/type` `{version, doc_type}` (also "enter by hand" from `failed`); `POST /documents/{id}/retry`; `POST /documents/{id}/move` `{version, set_id | null}`.

- [ ] **Step 1: Write failing tests**

```python
def test_correcting_records_old_and_new_and_keeps_the_extraction(ctx)
def test_confirm_is_blocked_by_missing_or_unchecked_fields(ctx)     # 409 incomplete
def test_confirm_then_edit_returns_to_needs_review(ctx)
def test_a_stale_version_is_refused(ctx)                            # 409 version_conflict
def test_invalid_values_are_refused(ctx)                            # 422
def test_changing_type_keeps_fields_with_the_same_name(ctx)
def test_a_failed_document_can_be_entered_by_hand_or_retried(ctx)   # retry resets attempts
def test_editing_is_refused_while_queued_or_processing(ctx)         # 409 not_ready
def test_move_needs_both_sets_unlinked_and_the_same_project(ctx)
def test_review_endpoints_respect_organization_project_and_permission(ctx)
```
- [ ] **Step 2: Run** — Expected: FAIL (405/404). **Step 3: Implement**; lock the row, bump `version`, audit correction, confirm, type change, retry, move. **Step 4: Run** `uv run pytest` — Expected: pass. **Commit** `feat(api): review, correct and confirm documents`.

---

### Task 6: Sets and shipments

**Files:**
- Modify: `app/documents/{service,router,schemas}.py`
- Test: `tests/test_document_sets.py`

**Interfaces — Consumes:** `checks.compare`, `shipments.service.add_shipment(context, data, origin="document")`, `shipments.service.load`.

**Produces:**
- `GET /document-sets/{id}` → `{id, project_id, shipment: {id, reference} | null, link_kind, documents[], differences[], missing_types[], blocked: str | null}`
- `GET /document-sets/{id}/shipment-draft` → partial `ShipmentIn` values (spec §6 mapping: seller → shipper, pickup, origin; buyer → consignee, delivery, destination; invoice → items, declared value; packing list → packages)
- `POST /document-sets/{id}/shipment` `{shipment: ShipmentIn, acknowledged_differences: bool}` → 201 `ShipmentDetail`
- `PUT` and `DELETE /document-sets/{id}/shipment-link`; `GET /shipments/{id}/documents` → list of sets

Errors (409): `not_confirmed`, `duplicate_type`, `already_linked`, `differences_not_acknowledged`, `project_mismatch`, `link_is_permanent`.

- [ ] **Step 1: Write failing tests**

```python
def test_the_draft_is_filled_from_both_documents(ctx)
def test_creating_links_the_set_and_marks_the_shipment_source(ctx)    # data_origin "document"; audit lists ids
def test_creating_twice_makes_one_shipment(ctx)                       # second: already_linked
def test_two_simultaneous_creates_make_one_shipment(ctx)              # two threads
def test_open_differences_must_be_acknowledged_and_are_audited(ctx)
def test_unconfirmed_or_duplicate_type_sets_cannot_create(ctx)
def test_one_document_is_enough_and_the_missing_type_is_named(ctx)
def test_attaching_never_changes_the_shipment_and_shows_differences(ctx)
def test_an_attached_link_can_be_removed_a_created_one_cannot(ctx)
def test_a_deleted_shipment_frees_the_set(ctx)
def test_shipment_create_needs_shipments_create_and_stays_in_scope(ctx)
```
- [ ] **Step 2: Run** — Expected: FAIL (404). **Step 3: Implement**; lock the set and its documents before checking. **Step 4: Run** `uv run pytest` — Expected: pass. **Commit** `feat(api): create shipments from document sets`.

---

### Task 7: Documents list, upload and set screen

**Files:**
- Create: `src/app/(app)/documents/page.tsx`, `documents/sets/[id]/page.tsx`, `src/lib/upload.ts`, `src/lib/upload.test.ts`, `e2e/documents.spec.ts`
- Modify: `src/components/app-shell.tsx` (nav "Documents" for `documents:view`), `next.config.ts` (`experimental.proxyClientMaxBodySize: "11mb"`), `playwright.config.ts` (API command ends `python -m app.devserver --port 8010`; env `WORKER_DATABASE_URL`, `DOCUMENT_STORAGE_DIR`, `DOCUMENT_RETRY_DELAYS="[1,1]"`); regenerate `openapi.json`, then `pnpm gen:api`

**Interfaces — Produces:** `upload.check(files: File[]) -> string | null` (at most 5; extension; 10 MB); `upload.send(files, projectId) -> Promise<setId>`, one request per file, reporting which file failed.

- [ ] **Step 1: Write failing tests**

```ts
it("refuses six files, a wrong type and a file over 10 MB with a plain message")
it("sends one request per file and reuses the first set id")
test("upload the matching pair and watch them get read")     // both reach "Needs review"
test("a file over 10 MB is refused by the server through the proxy")  // POST with the page's session: 413, list unchanged
test("a viewer sees documents but no upload button")
```
- [ ] **Step 2: Run** `pnpm test && pnpm e2e documents` — Expected: FAIL. **Step 3: Implement.** Lists poll every 2 s while anything is queued or processing; after 60 s say it is taking longer than usual. **Step 4: Run** `pnpm lint && pnpm typecheck && pnpm test && pnpm e2e` — Expected: pass. **Commit** `feat(web): documents list, upload and sets`.

---

### Task 8: Review screen

**Files:**
- Create: `src/app/(app)/documents/[id]/page.tsx`, `src/components/{document-preview,document-form}.tsx`, `document-form.test.tsx`
- Modify: `e2e/documents.spec.ts`

- [ ] **Step 1: Write failing tests**

```ts
it("marks low-confidence and missing fields and disables Confirm until resolved")
test("correct a low-confidence field, confirm, and see the change history")
test("an unreadable file can be entered by hand")
test("a failed reading can be retried")
```
Preview: images in `<img>`, PDF in `<iframe>`, both from `/api/v1/documents/{id}/file`. Label "Simulated reading". Fields have visible labels; flags use text and icon, not colour alone. A version conflict keeps the typed values and offers reload.

- [ ] **Step 2: Run** — Expected: FAIL. **Step 3: Implement.** **Step 4: Run** all web checks — Expected: pass. Take a screenshot of the review screen with a PDF and confirm the preview renders. **Commit** `feat(web): review documents`.

---

### Task 9: Create and attach, demo data and docs

**Files:**
- Create: `src/app/(app)/documents/sets/[id]/create/page.tsx`, `src/components/cargo-fields.tsx`, `apps/api/app/demo/documents.py`
- Modify: `cargo-editor.tsx` (use `CargoFields`), set page, shipment page (documents panel), `app/demo/{seed,router,logistics}.py`, `README.md`, `docs/{SYSTEM_ARCHITECTURE,DATABASE_DESIGN,SECURITY_AND_PRIVACY,API_SPECIFICATION,TESTING_STRATEGY,DEMO_SCENARIOS,PRODUCT_REQUIREMENTS}.md`, `docs/ADR/0004-postgres-job-queue.md`
- Test: `tests/test_seed.py`, `e2e/documents.spec.ts`

**Interfaces — Produces:** `CargoFields({items, packages, onItems, onPackages})`; `demo.documents.seed(db, org_id)` and `clear(db, org_id) -> list[str]` (storage keys to remove after commit).

- [ ] **Step 1: Write failing tests**

```python
def test_seed_adds_sets_in_each_state_once()      # confirmed pair, pair with differences, one failed
def test_reset_replaces_documents_and_removes_their_files()
```
```ts
test("matching pair: confirm both, create the shipment, see its documents")
test("differences must be acknowledged before creating")
test("attach a set to an existing shipment and remove the link")
```
- [ ] **Step 2: Run** — Expected: FAIL. **Step 3: Implement.** README covers the worker, the role command and the samples. Existing e2e "correct parties and cargo" must still pass after the refactor.
- [ ] **Step 4: From a fresh database** (`docker compose down -v`, up, migrate, seed) run `uv run ruff check . && uv run ruff format --check . && uv run mypy app && uv run pytest` and `pnpm lint && pnpm typecheck && pnpm test && pnpm e2e` — Expected: all pass. This deletes only this project's local data.
- [ ] **Step 5: Commit** `feat: create shipments from documents`, `docs: document intelligence`.
