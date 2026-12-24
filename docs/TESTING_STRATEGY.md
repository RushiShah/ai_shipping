# Testing strategy

| Level | Tool | Covers |
|---|---|---|
| API | pytest against real PostgreSQL | rules, permissions, isolation, audit, migrations |
| Web | Vitest | API client, navigation by permission, redirects |
| End to end | Playwright | sign-in, administration, shipment lifecycle, import, dashboard drill-down, documents to shipment |

- Tests are written before the code.
- Anything that runs as its own process gets a test that starts it that way.
- The worker is tested one job at a time with a chosen "now", so no test waits.
- Every endpoint that takes an ID needs a test that another organization's ID gives 404.
- Every new permissioned endpoint is added to the matrix in `tests/test_permissions.py`.
- Every new dashboard number needs a reconciliation assertion in `tests/test_dashboard.py`.
- AI evaluation will be documented when those features exist. Walkthroughs are in
  [DEMO_SCENARIOS.md](DEMO_SCENARIOS.md).
