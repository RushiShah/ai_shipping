# AI agent design

## What the assistant does

A person asks a question in the **AI Command Center**. A *planner* picks which lookups answer
it. Each lookup is a typed tool that reads records under that person's own permissions. Code
then composes the answer from what the tools returned, so every line can be traced to a record.

```
question ──> planner ──> tool calls ──> read-only tools ──> statements with links
             (rules, or              (same permission and
              a Claude model)         project checks as the screens)
```

The model, when one is used, never writes the answer and never sees the records.

## The two planners

| Setting `ASSISTANT_PLANNER` | Behaviour |
|---|---|
| `rules` (default) | Fixed patterns. No key, no network. |
| `claude` | A Claude model picks the tools (`ASSISTANT_MODEL`, default `claude-opus-5-6`). |

For `claude`, set `ANTHROPIC_API_KEY`. What is sent: the question, the shipment reference a
follow-up refers to, and the tool definitions. If the call fails, times out (20 s), is declined
or returns an unfinished turn, the rule planner answers and the answer says so.

The model planner has been tested against a stand-in client only. **It has not been run against
the real API**, because no key was available while building.

## Agents and their tools

An "agent" here is a named group of tools, shown on each part of an answer.

| Agent | Tools | Needs |
|---|---|---|
| Tracking | `shipment_status`, `shipment_search` | `shipments:view` |
| Delay Risk | `delay_risk` | `shipments:view` |
| Carrier Intelligence | `carrier_performance`, `carrier_compare` | `carriers:view`, `shipments:view` |
| Cost Optimization | `route_costs` | `shipments:view` |
| Invoice Audit | `invoice_findings` | `invoices:view`, all projects |
| Document | `document_problems` | `documents:view` |
| Exception Resolution | `open_exceptions` | `exceptions:view` |
| Knowledge | `find_procedures` | `knowledge:view` |
| Reporting | `operations_summary` | `dashboard:view`, `shipments:view` |

## Limits

- At most 6 tool calls a question; no tool calls another.
- Each tool runs in its own read-only transaction with a 5 second statement timeout.
- 20 questions a minute for a person; conversations are deleted after 90 days.
- Every answer keeps its trace: agent, tool, inputs, outcome and duration.

## Adding a tool

Add the function and its argument schema to `app/assistant/tools.py`, register it in
`REGISTRY` with the permissions it needs, and add a rule to `app/assistant/planner.py`. Tools
must only read. Anything that changes data is an *action* (see [AI guardrails](AI_GUARDRAILS.md)).
