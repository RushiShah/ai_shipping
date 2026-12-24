# Phase 2: Document Intelligence (commercial invoice and packing list)

**Status:** awaiting approval
**Builds on:** `2026-12-24-foundation-core-logistics-design.md`. Its rules (tenant isolation with
row-level security, `module:action` permissions, project-limited access, audit, tests first)
apply here unchanged.

## 1. Intent

A shipment operator receives a commercial invoice and a packing list, and today would retype them.
In this phase they upload both, check what was read, see where the two disagree, and create a
shipment from them (PRD Journey 1).

**Done means:** a user can upload, review, correct, compare, and create a shipment from
document data, and every value can be traced to its document and to whoever changed it.

### Goals

- Upload PDF, PNG and JPG files safely.
- Identify the document type and extract its fields, with a confidence per field.
- Review and correct, keeping the original values and the history.
- Flag missing mandatory fields and disagreements between documents.
- Create a shipment from a reviewed pair, or attach documents to an existing shipment.
- Failures are visible and retryable.

### Non-goals

Real OCR or AI extraction, other document types, highlighting the exact spot on a page,
S3 or cloud storage, Redis, email ingestion, splitting one file that contains several documents,
retention policies.

### Anti-goals

- Extracted values becoming business data without a person confirming them.
- One organization or project reaching another's files.
- The mock passing for real reading. The screen labels results "Simulated reading".

## 2. Approaches

| | Approach | Trade-off |
|---|---|---|
| A | Extract during the upload request | Simplest. Breaks with a slow real service. |
| **B** | **Background worker, queue in PostgreSQL** | **Chosen.** Survives restarts, no new infrastructure, one more process. |
| C | Redis and a queue library | Higher throughput, another service, two stores to keep consistent. |

## 3. Concepts

- **Document set:** the documents for one consignment. It belongs to one project, holds any number
  of documents, and may be linked to one shipment. Files uploaded together form one set. A single
  file is a set of one, and more can be added later. A shipment may have several sets.
- **Document:** one stored file. Its status is:

```text
queued -> processing -> needs_review -> confirmed
                    \-> failed -> (retry) queued
                              \-> (enter by hand) needs_review
```

- **Extraction:** what the extractor returned for one attempt. It is never edited.
- **Reviewed data:** the current values, starting as a copy of the extraction.
- **Change:** one corrected value: field, old value, new value, who, when.

Editing a confirmed document returns it to `needs_review`. If its set already produced a
shipment, the shipment is not changed; the difference is shown on the shipment.

## 4. Fields

`*` marks a mandatory field. A document cannot be confirmed while one is missing or invalid.

**Commercial invoice:** invoice number\*, invoice date\*, seller name\*, seller address, city,
country, buyer name\*, buyer address, city, country, currency\*, total value\*, gross weight and
unit. Line items (at least one\*): description\*, quantity\*, unit price, country of origin.

**Packing list:** packing list number, date, invoice reference, shipper name, consignee name\*,
gross weight, net weight, weight unit. Item lines: description, quantity. Packages (at least
one\*): identifier, count\*, weight\*, unit\*, length, width, height, dimension unit.

Fields with confidence below **0.80** are highlighted. Each must be edited or ticked "checked"
before the document can be confirmed. Extractor output is untrusted input: it is validated
against these field types like any user input.

## 5. Checks

Deterministic, computed when read, so they never go stale. Each result names the field, both
values, both documents and why it was flagged.

| Check | Flag when |
|---|---|
| Invoice reference on packing list vs invoice number | they differ |
| Buyer vs consignee, seller vs shipper | names differ, ignoring case, spacing and punctuation |
| Total item quantity | totals differ |
| Quantity per description | a matched description differs, or one side lacks it |
| Gross weight | differs by more than 1% after unit conversion |
| Invoice arithmetic | sum of quantity x unit price differs from total by more than 0.01 (only if every line has a price) |
| Packing list weights | package weights do not add up to gross weight (1%), or net exceeds gross |

A check is skipped when either value is absent. When a set is linked to a shipment, consignee,
shipper, item quantity and weight are also compared with the shipment.

Differences do not block confirming a document. Creating a shipment with open differences
requires the user to tick that they have seen them. The differences seen are recorded in the audit
entry.

## 6. Creating or attaching a shipment

- **Create:** allowed when every document in the set is confirmed, the set has no shipment, and
  the user holds `shipments:create`. It opens a pre-filled form: parties, addresses, items and
  declared value from the invoice; packages from the packing list. The user supplies reference and
  mode, can edit anything, then creates. The normal shipment rules apply. The shipment's source
  records that it came from documents.
- A set with only one of the two documents can still create a shipment; the screen says which is
  missing.
- A set with two documents of the same type cannot create a shipment until one is removed or moved
  to another set.
- **Attach:** link a set to an existing shipment in the same project. This never changes the
  shipment.
- The shipment page lists its documents and their differences.

## 7. Processing

- A worker process (`python -m app.documents.worker`) claims jobs from a `document_jobs` table
  using `FOR UPDATE SKIP LOCKED`.
- Three automatic attempts, with waits of 10 and 60 seconds. Then `failed`, with a plain-language
  reason. A manual retry starts again.
- A job locked for more than 5 minutes is taken back, and counts as an attempt.
- Saving an extraction and changing the status happen in one transaction, so a crash cannot leave
  half a result.
- The screen polls while anything is `queued` or `processing`. After a minute it says processing is
  taking longer than usual.

**Tenant isolation.** The worker connects as a new database role, `logistics_worker`, which does
not bypass row-level security. That role alone may see job rows (ids only) across organizations.
To process one, it sets that organization's context, and every other table is filtered as usual.
The README gives the command to add the role to an existing local database without losing data.

## 8. Adapters

Each is an interface with one local implementation.

| Adapter | Now | Later |
|---|---|---|
| Storage | local folder, outside the web root | S3 |
| Extractor | mock | Textract or an AI service |
| Malware scanner | stand-in that rejects the standard EICAR test file | real scanner |

**The mock** recognizes sample files by their content hash. The samples are generated into
`samples/documents/` and cover: a matching pair, a pair with differences, a low-confidence scan, a
missing mandatory field, a failure that succeeds on retry, and a failure that never succeeds. Any
other file fails with "The simulated reader only understands the sample files", and can be entered
by hand.

## 9. File safety

- 10 MB per file, 5 files per upload. The limit is enforced while the request arrives, including
  through the web app's proxy.
- PDF, PNG and JPG only. The file's opening bytes must match its extension.
- The file is scanned before it is stored. A rejected file is not kept; the attempt is audited.
- Stored under a generated name. The user's filename is only ever displayed.
- Downloads and previews go through an authorized API endpoint with `nosniff` and safe headers.
  There are no public file addresses.
- Uploading a file already present in the project shows a warning and is allowed.

## 10. Permissions

New: `documents:view`, `documents:create`, `documents:update` (correct, confirm, retry, link),
`documents:delete`.

| Role | view | create | update | delete |
|---|---|---|---|---|
| Organization Administrator, Operations Manager | yes | yes | yes | yes |
| Shipment Operator, Compliance | yes | yes | yes | |
| Finance, Analyst / Viewer | yes | | | |

Existing organizations' built-in roles receive these through a migration. Custom roles do not.
Project-limited users see only sets in their projects.

A document can be deleted only while its set has no shipment. Deleting removes the file; the audit
entry remains.

## 11. Screens

- **Documents:** a list filtered by status, type and project, with upload.
- **Set:** its documents, the differences, and "Create shipment" or "Attach to shipment".
- **Review:** the file beside its fields, with low-confidence and missing fields marked, the page
  number for each value where known, change history, confirm, retry and enter by hand. The type can
  be changed; fields with the same name are kept.
- **Shipment page:** a documents panel.

Demo data adds a few sets in different states. Demo reset also removes stored files.

Audited: upload, rejection, correction, confirm, type change, retry, delete, link, and shipment
creation with the source document ids.

## 12. Testing

API tests for each rule above, including cross-organization and cross-project attempts on every
document endpoint and on the worker. The worker is tested by running single jobs directly.
Browser tests cover the matching pair through to a shipment, a pair with differences, and a failure
with retry.

## 13. Left to the builder

Table and column layout, endpoint paths, how sample files are generated, how PDFs are previewed,
and screen layout within the current design.
