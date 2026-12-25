# AI guardrails

## Rules the code enforces

| Rule | How |
|---|---|
| Money, dates, risk and findings are calculated by code | The model can only name tools and arguments |
| No free access to the database | A fixed tool list; arguments validated against schemas |
| No more access than the person has | Each tool checks permissions, organization and projects; row-level security underneath |
| Asking changes nothing | Tools run in read-only transactions |
| Actions need a second person | Request → approve → execute once; the requester cannot approve |
| What was approved is what happens | At execution the record's version and the requester's permission are checked again |
| Text in records is data | No record content reaches the planner |
| Evidence is shown | Each line is marked fact, calculated, prediction, recommendation or missing, with links |
| Refusals are visible | A tool the person may not use is reported as not available |
| Old answers follow current access | An answer is hidden if the permission or project behind it was removed |

## The one automatic change

An administrator may switch on **escalate overdue exceptions** (Administration → Automation).
It is off by default, changes only a case's status, is written to the audit log, and
`AUTOMATION_KILL_SWITCH=true` stops it for every organization.

## What is simulated

Document reading, tracking events, carrier booking and support cases, customer messages and the
default planner are simulations, and are labelled where they appear.

## What the guardrails do not do

- Delay risk and compliance findings are fixed rules, not predictions from a trained model and
  not legal determinations. HS code suggestions come from a short built-in list.
- An approver can still approve a poor action. The preview shows what will happen; judgement
  stays with the person.
