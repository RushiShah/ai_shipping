# Modular monolith

Status: accepted (2026-12-24)

## Decision

One FastAPI application organized by domain module.

## Why

The PRD asks to avoid premature microservices.

## Consequences

Services are extracted only when scale or reliability needs it.
