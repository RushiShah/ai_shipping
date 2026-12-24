# Plan A: Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A running web app where users sign in, pick an organization, and administer users, roles and projects, with tenant isolation, permissions and audit enforced by the API.

**Architecture:** FastAPI modular monolith over PostgreSQL with row-level security; Next.js web app that proxies `/api/*` to the API. Server-side sessions in the database.

**Tech Stack:** Python 3.13, uv, FastAPI, SQLAlchemy 2 (sync), psycopg 3, Alembic, argon2-cffi, pytest; Node 24, pnpm, Next.js (App Router), TypeScript, Tailwind, shadcn/ui, Vitest, Playwright.

**Spec:** `docs/superpowers/specs/2026-12-24-foundation-core-logistics-design.md`

## Global Constraints

- No real API keys; no external services in this plan.
- PostgreSQL in Docker on host port **5433**.
- API prefix `/api/v1`. Modules live in `apps/api/app/<module>/` as `router.py`, `service.py`, `repository.py`, `models.py`, `schemas.py` (only the files a module needs).
- Every tenant table has `organization_id uuid not null` and an RLS policy (`ENABLE` and `FORCE`).
- Runtime DB role `logistics_app` (not owner, no BYPASSRLS); migrations run as `logistics_owner`.
- IDs are UUIDs. Timestamps are `timestamptz` in UTC.
- Permission strings are `module:action`.
- Errors are JSON `{"error": {"code": str, "message": str}}`.
- Commits authored by the repo's configured user, with no AI or co-author trailers.

## Review Focus

1. Email typed with capitals or spaces: sign-in works; a second user differing only by case is rejected.
2. Admin adds an email that already exists in another organization: a membership is created, the password is **not** changed or revealed.
3. The last active Organization Administrator is demoted, deactivated, or their role stripped: rejected.
4. A role or membership changes while the user is signed in: the next request reflects it.
5. A pooled DB connection is reused, or a request commits mid-way: organization context never leaks and never silently disappears.

---

### Task 1: API scaffold and test harness

**Files:**
- Create: `docker-compose.yml`, `docker/initdb/01-roles.sql`, `.gitignore`, `.env.example`
- Create: `apps/api/pyproject.toml`, `apps/api/app/main.py`, `apps/api/app/config.py`, `apps/api/app/db.py`, `apps/api/app/errors.py`, `apps/api/app/logging.py`
- Test: `apps/api/tests/conftest.py`, `apps/api/tests/test_health.py`

**Interfaces — Produces:**
- `config.settings`: `database_url`, `migration_database_url`, `env`, `cookie_secure`
- `db.Base`; `db.get_db() -> Iterator[Session]`; `db.set_context(session, *, org_id: UUID | None = None, user_id: UUID | None = None)`
- `errors.AppError(status: int, code: str, message: str)`
- `main.app`; fixtures `client` (TestClient), `db_session` (app role), `owner_session`

- [ ] **Step 1:** Compose file: `postgres:17`, port `5433:5432`, database `logistics` plus `logistics_test`, roles created by the init script. `.gitignore` covers `.env`, `node_modules`, `.venv`, `.next`, test output.
- [ ] **Step 2:** `docker compose up -d --wait`. Expected: container healthy.
- [ ] **Step 3: Failing test**

```python
def test_health_and_ready(client):
    assert client.get("/api/v1/health").json() == {"status": "ok"}
    assert client.get("/api/v1/ready").json() == {"status": "ready"}

def test_unknown_route_uses_error_shape(client):
    r = client.get("/api/v1/nope")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
```

- [ ] **Step 4:** `uv run pytest` in `apps/api`. Expected: FAIL (no `app`).
- [ ] **Step 5:** Implement. `set_context` stores values in `session.info`; an `after_begin` listener applies `set_config('app.current_org'|'app.current_user', value, true)`, so context survives commits and dies with the transaction. Request middleware adds `X-Correlation-ID` and JSON logs.
- [ ] **Step 6:** `uv run pytest`. Expected: PASS. Commit `feat(api): scaffold service and test database`.

### Task 2: Identity and audit schema with row-level security

**Files:**
- Create: `apps/api/app/identity/models.py`, `apps/api/app/audit/models.py`, `apps/api/app/audit/service.py`, `apps/api/alembic.ini`, `apps/api/migrations/`
- Test: `apps/api/tests/test_rls.py`, `apps/api/tests/factories.py`

**Interfaces — Produces:**
- Global tables: `users(id, email unique lower-cased, full_name, password_hash, must_change_password)`, `sessions(id, token_hash, csrf_token, user_id, organization_id null, expires_at, last_seen_at, revoked_at)`, `login_attempts(email, at, succeeded)`
- Tenant tables: `organizations(id, name, settings jsonb)`, `roles(id, organization_id, name, template_key)`, `role_permissions(role_id, organization_id, permission)`, `memberships(id, organization_id, user_id, role_id, is_active, all_projects)`, `membership_projects(membership_id, project_id, organization_id)`, `projects(id, organization_id, name, is_active)`, `audit_logs(id, organization_id, actor_user_id, action, entity_type, entity_id, before jsonb, after jsonb, correlation_id, created_at)`
- Composite foreign keys `(role_id, organization_id)`, `(membership_id, organization_id)`, `(project_id, organization_id)`
- `audit.service.record(db, *, org_id, actor_id, action, entity_type, entity_id, before=None, after=None) -> None`
- `factories.make_org(name) -> Organization`, `make_user(org, role_template, email=None, password="Passw0rd!2026") -> User`

- [ ] **Step 1: Failing tests**

```python
def test_no_context_sees_no_tenant_rows(db_session, two_orgs): assert count(db_session, Project) == 0
def test_context_limits_rows_to_one_org(db_session, two_orgs):  # set_context(org_id=a) -> only a's project
def test_cannot_insert_row_for_another_org(db_session, two_orgs):  # raises ProgrammingError
def test_cross_org_role_reference_rejected(owner_session, two_orgs):  # raises IntegrityError
def test_audit_rows_cannot_be_updated_or_deleted(db_session, two_orgs):  # both raise ProgrammingError
def test_context_survives_commit_and_does_not_leak(db_session, two_orgs):
    # commit, query again -> still org a; a new Session without context -> 0 rows
```

- [ ] **Step 2:** Run. Expected: FAIL (no tables).
- [ ] **Step 3:** Models and migration. Policy: `organization_id = nullif(current_setting('app.current_org', true),'')::uuid`. `memberships` also allows SELECT where `user_id` = `app.current_user`; `organizations` allows SELECT where the current user has a membership. Revoke UPDATE, DELETE on `audit_logs` from `logistics_app`.
- [ ] **Step 4:** Run. Expected: PASS. Commit `feat(api): identity and audit schema with row-level security`.

### Task 3: Authentication

**Files:**
- Create: `apps/api/app/identity/passwords.py`, `sessions.py`, `auth_router.py`, `deps.py`, `schemas.py`
- Test: `apps/api/tests/test_auth.py`

**Interfaces — Produces:**
- `POST /auth/login {email,password}` -> `Me`, sets cookie `session` (httpOnly, SameSite=Lax)
- `POST /auth/logout`, `GET /auth/me`, `POST /auth/organization {organization_id}`, `POST /auth/password {current_password,new_password}`
- `Me = {user:{id,email,full_name,must_change_password}, organizations:[{id,name}], organization:{id,name}|null, permissions:[str], csrf_token:str}`
- `deps.current_session`, `deps.current_context -> Context(db, user, org_id, membership, permissions: frozenset[str], project_ids: frozenset[UUID] | None)`
- Header `X-CSRF-Token` required on POST, PUT, PATCH, DELETE except login

Values: idle timeout 2 h, absolute 12 h; 5 failed attempts per email in 15 min -> 429 `too_many_attempts`; new password at least 12 characters; one organization is selected automatically.

- [ ] **Step 1: Failing tests** — `test_login_sets_httponly_cookie_and_returns_me`, `test_email_is_case_and_space_insensitive`, `test_wrong_password_and_unknown_email_give_same_401`, `test_sixth_failure_is_429_even_with_right_password`, `test_missing_csrf_is_403`, `test_logout_revokes_session`, `test_expired_and_idle_sessions_are_401`, `test_selecting_foreign_org_is_403`, `test_deactivated_membership_is_403_on_next_request`, `test_must_change_password_blocks_tenant_endpoints` (403 `password_change_required`), `test_password_change_revokes_other_sessions`
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement. Store only the SHA-256 of the session token; Argon2id via `argon2-cffi`; verify against a dummy hash for unknown emails; permissions are read per request.
- [ ] **Step 4:** Run. Expected: PASS. Commit `feat(api): session authentication`.

### Task 4: Permissions and administration API

**Files:**
- Create: `apps/api/app/identity/permissions.py`, `repository.py`, `service.py`, `admin_router.py`, `apps/api/app/audit/router.py`
- Test: `apps/api/tests/test_permissions.py`, `test_admin.py`

**Interfaces — Produces:**
- `permissions.ALL: frozenset[str]`, `permissions.ROLE_TEMPLATES: dict[str, frozenset[str]]`, `permissions.require(perm: str) -> Depends` yielding `Context`
- `service.create_organization(db_owner, name) -> Organization` (with the six template roles)
- `GET/POST /users`, `PATCH /users/{membership_id}`; `GET/POST /roles`, `PUT /roles/{id}/permissions`; `GET /permissions`; `GET/POST /projects`, `PATCH /projects/{id}`; `GET/PATCH /organization`; `GET /audit-logs?entity_type&actor_id&page&page_size`
- List response `{items, total, page, page_size}`; `page_size` max 100

Permissions: `organization:view|update`, `users:view|create|update`, `roles:view|create|update`, `projects:view|create|update`, `audit:view`, `carriers:view|create|update|delete`, `shipments:view|create|update|delete|cancel|export`, `dashboard:view`, `demo:execute`.

| Template key | Permissions |
|---|---|
| `org_admin` | all |
| `ops_manager` | `shipments:*`, `carriers:view|create|update`, `dashboard:view`, `projects:view`, `users:view`, `organization:view`, `audit:view` |
| `operator` | `shipments:view|create|update|export`, `carriers:view`, `dashboard:view`, `projects:view` |
| `finance`, `compliance` | `shipments:view|export`, `carriers:view`, `dashboard:view`, `projects:view` |
| `viewer` | `shipments:view`, `carriers:view`, `dashboard:view`, `projects:view` |

- [ ] **Step 1: Failing tests** — `test_each_admin_endpoint_rejects_each_role_without_permission` (parametrized matrix), `test_admin_of_a_cannot_read_or_change_b` (every id route returns 404), `test_create_user_returns_temporary_password_once`, `test_adding_existing_email_keeps_their_password` (`temporary_password is None`, old password still signs in), `test_duplicate_member_is_409`, `test_last_admin_cannot_be_demoted_deactivated_or_stripped` (409 `last_admin`), `test_cannot_grant_permissions_you_do_not_hold` (403), `test_unknown_permission_is_422`, `test_role_change_applies_on_next_request`, `test_every_write_creates_audit_row_without_password_fields`
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement. Last-admin check locks the organization row (`FOR UPDATE`) first.
- [ ] **Step 4:** Run. Expected: PASS. Commit `feat(api): roles, permissions and administration`.

### Task 5: Demo seed

**Files:**
- Create: `apps/api/app/demo/seed.py`
- Test: `apps/api/tests/test_seed.py`

**Interfaces — Produces:** `uv run python -m app.demo.seed` creating organizations "Northwind Logistics (Demo)" and "Contoso Freight (Demo)", one user per template as `<template_key>@northwind.example` and `admin@contoso.example`, password from `DEMO_PASSWORD` (default `DemoPass!2026`), and two projects each. `organizations.settings.is_demo = true`. Refuses when `env == "production"`.

- [ ] **Step 1:** Tests `test_seed_is_repeatable` (run twice, same counts), `test_seed_refuses_production`. Run: FAIL.
- [ ] **Step 2:** Implement. Run: PASS. Commit `feat(api): demo organizations and users`.

### Task 6: Web application

**Files:**
- Create: `apps/web/` (create-next-app, shadcn/ui), `next.config.ts` (rewrite `/api/:path*` to `API_URL`, default `http://127.0.0.1:8000`)
- Create: `src/lib/api.ts`, `src/lib/session.tsx`, `src/components/app-shell.tsx`, `src/components/states.tsx`
- Create pages: `/login`, `/select-organization`, `/change-password`, `/` (placeholder overview), `/admin/users`, `/admin/roles`, `/admin/projects`, `/admin/organization`, `/admin/audit`
- Test: `src/lib/api.test.ts`, `src/components/app-shell.test.tsx`, `e2e/auth.spec.ts`

**Interfaces — Produces:**
- `api<T>(path: string, init?: {method?, body?, query?}) => Promise<T>`; throws `ApiError{status, code, message}`; sends CSRF header; on 401 redirects to `/login`
- `useSession(): {me: Me, can(perm: string): boolean, reload()}`
- `<Loading/>`, `<Empty/>`, `<ErrorState error retry/>`; API types generated by `openapi-typescript` into `src/lib/schema.d.ts` (`pnpm gen:api`)

- [ ] **Step 1:** Failing Vitest tests: `adds CSRF header on writes`, `throws ApiError with server code`, `nav hides Administration without permission`, `shows demo data badge for demo organization`.
- [ ] **Step 2:** Run `pnpm test`. Expected: FAIL.
- [ ] **Step 3:** Implement client, shell and pages with loading, empty, error and success states and labelled form fields.
- [ ] **Step 4:** `pnpm test && pnpm typecheck && pnpm build`. Expected: PASS.
- [ ] **Step 5:** Playwright against the seeded database: `admin signs in, creates a user, sees it in the audit log`; `viewer sees no Administration and /admin/users shows not allowed`. Expected: PASS. Commit `feat(web): sign-in and administration`.

### Task 7: CI and documentation

**Files:**
- Create: `.github/workflows/ci.yml`, `README.md`, `docs/SYSTEM_ARCHITECTURE.md`, `docs/DATABASE_DESIGN.md`, `docs/SECURITY_AND_PRIVACY.md`, `docs/TESTING_STRATEGY.md`, `docs/ADR/0001-modular-monolith.md`, `0002-row-level-security.md`, `0003-server-side-sessions.md`, `docs/PRODUCT_REQUIREMENTS.md` (pointer to `requirements.md`)

- [ ] **Step 1:** CI jobs: API (`ruff check`, `mypy app`, `pytest` with the compose database), web (`pnpm lint`, `typecheck`, `test`, `build`).
- [ ] **Step 2:** Run every CI command locally. Expected: all pass.
- [ ] **Step 3:** Follow the README from a fresh database (`docker compose down -v`, then setup steps). Expected: seeded sign-in works. Commit `docs: foundation documentation and CI`.

## After this plan

Plan B (core logistics) is written against the interfaces that actually shipped here.
