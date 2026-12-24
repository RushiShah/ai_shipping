# API

The contract is generated from the code. With the API running, open
<http://127.0.0.1:8000/docs>; a committed copy is in
[apps/web/openapi.json](../apps/web/openapi.json). All paths start with `/api/v1`.

- Sign in with `POST /auth/login`; keep the session cookie and send the returned `csrf_token`
  as `X-CSRF-Token` on every POST, PUT, PATCH and DELETE.
- Lists take `page` and `page_size` (at most 100) and return `{items, total, page, page_size}`.
- Errors are `{"error": {"code": "...", "message": "..."}}`.

## Documents

`POST /documents` takes one file (multipart `file`, plus `project_id` to start a set or
`set_id` to add to one). Review uses `PATCH /documents/{id}` and `POST
/documents/{id}/confirm|type|retry|move`, each with the document's `version`. Sets are at
`/document-sets/{id}`, with `shipment-draft`, `shipment` and `shipment-link` below.

| Code | Status | Meaning |
|---|---|---|
| `not_authenticated` | 401 | No valid session |
| `csrf_failed`, `forbidden` | 403 | Token missing, or the role lacks the permission |
| `no_organization`, `membership_inactive`, `password_change_required` | 403 | Session not ready |
| `cannot_grant` | 403 | Would give or change more access than you have |
| `not_demo` | 403 | Demo actions are only for demo organizations |
| `not_found` | 404 | Missing, or in another organization or project |
| `version_conflict` | 409 | The record changed since you read it |
| `invalid_transition` | 409 | The lifecycle does not allow that move |
| `duplicate_reference`, `duplicate_tracking`, `duplicate_code`, `duplicate_name`, `already_member` | 409 | Already exists |
| `last_admin`, `carrier_in_use`, `not_a_draft` | 409 | Not allowed in the current state |
| `too_many_attempts` | 429 | Sign-in temporarily blocked |
| `validation_error`, `invalid_file`, `missing_columns`, `unknown_columns`, `too_many_rows` | 422 | Bad input |
| `file_too_large` | 413 | CSV over 2 MB, or document over 10 MB |
| `unsupported_file` | 415 | Not a PDF, PNG or JPG, or the content disagrees with the name |
| `file_rejected`, `inactive_project` | 422 | Failed the malware check; the project is inactive |
| `file_missing` | 404 | The stored file is gone |
| `not_ready`, `incomplete` | 409 | Wrong document state; fields still missing or unchecked |
| `set_linked`, `already_linked`, `link_is_permanent`, `project_mismatch` | 409 | The set's shipment link forbids it |
| `not_confirmed`, `duplicate_type`, `differences_not_acknowledged` | 409 | The set cannot create a shipment yet |
