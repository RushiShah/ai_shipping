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
- The assistant's planner is tested with fixed questions and expected tool calls; the model
  planner with a stand-in client. Tools are tested for permissions, projects and read-only use.
  There is no scored evaluation of a real model's choices yet.
- Not covered: load testing, a public-server deployment, and any real outside provider.
- Walkthroughs are in [DEMO_SCENARIOS.md](DEMO_SCENARIOS.md).
