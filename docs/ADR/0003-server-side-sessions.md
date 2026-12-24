# Server-side sessions instead of JWT

Status: accepted (2026-12-24)

## Decision

Store sessions in PostgreSQL behind an httpOnly cookie.

## Why

Access can be revoked at once and permissions are never stale.

## Consequences

Each request reads the database.
