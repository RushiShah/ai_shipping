# Remaining work: Phases 5, 6, 7 and production readiness

Source: `requirements.md` sections 5.7–5.12, 6, 9–16, 20. The product owner asked for this to be
built without further questions, using the builder's recommendation, with simulated data and mock
providers wherever a key would be needed.

## Order

1. **Phase 5 — AI Command Center and agents** (read only).
2. **Phase 6 — Exceptions, approvals and controlled actions.**
3. **Phase 7 — Compliance assistance, reports, knowledge search, limited policy automation.**
4. **Production readiness — containers, CI, hardening, operations documents.**

Each step ends with its tests green; the merge into `main` happens once, after all four.

## Rules that hold everywhere

- Calculations and business rules are deterministic code. A language model may only choose tools
  and word summaries, and its output is validated against a schema.
- AI tools use the same permission, organization and project checks as the screens.
- Read tools and action tools are separate. Nothing changes without a person's approval, except
  the narrow policy in Phase 7 that an administrator switches on.
- Text from documents, notes and records is data. It is never read as an instruction.
- Anything simulated is labelled as simulated.

## Approaches to the assistant

| Approach | Trade-off |
|---|---|
| Model writes SQL | Flexible, unsafe; forbidden by 11.3 |
| Model calls tools and writes the whole answer | Natural wording; can state things no record says; needs a key to work at all |
| **Planner picks typed tools, code composes the answer from tool results** | Plainer wording; every statement traceable; works with a mock planner |

**Chosen:** the third. The planner is a small interface. The default is a rule-based mock that
needs no key. A model-backed planner can be configured; it only returns a list of tool calls.

## Phase 5

- Tools, each owned by one agent: shipment search and shipment status (Tracking), risk list
  (Delay Risk), carrier performance and carrier comparison (Carrier Intelligence), route cost per
  kilogram (Cost Optimization), invoice findings (Invoice Audit), document problems (Document),
  operations summary and weekly report (Reporting).
- Each result is a list of statements tagged **fact**, **calculated**, **prediction**,
  **recommendation** or **missing**, with links to records, the source and how fresh it is.
- Limits: at most 6 tool calls a question, a database statement timeout, no tool calls another.
- Tools run in a read-only transaction.
- Conversations belong to the person who started them. Follow-ups may refer to "it" or "that
  shipment". Each answer keeps its execution trace: agent, tool, inputs, outcome, duration.
- Permission `assistant:use` for every role; a tool the person may not use is reported as not
  available to them, never silently skipped.

## Phase 6

- Exceptions: created by hand or by detection (delay, high risk, stale tracking, customs hold,
  failed delivery, disputed invoice, document mismatch). Category, severity, owner, status, due
  date, links, comments, activity history, resolution time.
- Actions: reassign carrier, request pickup change, notify customer, open carrier support case,
  escalate, prepare invoice dispute. Each has an input schema and a permission.
- Approval: pending → approved/rejected/expired/cancelled; approved → executed or failed. The
  requester cannot approve. Everything is re-checked at execution. One execution per approval.
- External effects go through adapters that only simulate. Dry run shows what would happen.

## Phase 7

- Compliance: document requirements by mode and lane, presence and field checks, HS code
  suggestions from a reference list (suggestions, never determinations), restricted-goods flags,
  review status, rule versions.
- Reports: shipment, carrier, cost, invoice and exception reports with filters; CSV, Excel and
  PDF export; a generated plain summary; who generated what with which filters.
- Knowledge: approved procedure documents, searched with PostgreSQL full-text search (no vector
  database or embedding key needed), cited in assistant answers.
- Policy automation: only "escalate an overdue exception", off by default, with a kill switch.
- Warehouse visibility is left out: the requirements mark it optional and no demo scenario
  needs it.

## Not possible from here

Real carrier, tracking, mapping, OCR and email services, a live server deployment and a load
test at production scale need accounts that do not exist yet. The adapters and the deployment
files are provided and labelled as untested against the real thing.
