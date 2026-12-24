# Row-level security as a second barrier

Status: accepted (2026-12-24)

## Decision

Scope queries in code and enforce the same rule with PostgreSQL policies.

## Why

One forgotten filter must not leak another organization's data.

## Consequences

Every transaction needs a context; every tenant table needs a policy.
