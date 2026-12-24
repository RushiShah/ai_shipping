# Testing strategy

| Level | Tool | Covers |
|---|---|---|
| API | pytest against real PostgreSQL | rules, permissions, isolation, audit, migrations |
| Web | Vitest | API client, navigation by permission, redirects |
| End to end | Playwright | sign-in, user creation, audit, role restrictions |

- Tests are written before the code.
- Every endpoint that takes an ID needs a test that another organization's ID gives 404.
- Every new permissioned endpoint is added to the matrix in `tests/test_permissions.py`.
- Demo scenarios and AI evaluation will be documented when those features exist.
