# 0004: Document jobs are queued in PostgreSQL

**Status:** accepted

## Context

Reading a document can be slow and can fail, so it cannot run inside the upload request.

## Decision

A `document_jobs` table, claimed with `FOR UPDATE SKIP LOCKED` by a separate worker process.
The worker uses its own database role that may see job ids across organizations and must take
on an organization to see anything else.

## Consequences

- A document and its job are saved together, so neither can be lost.
- No Redis or broker to run.
- The worker polls every second, and handles one document at a time; run more processes for
  more throughput.
- If volume outgrows this, the queue can move to a dedicated service behind `worker.py`.

## Alternatives

Extracting during the request (breaks with a slow real service); Redis with a queue library
(another service, and two stores to keep consistent).
