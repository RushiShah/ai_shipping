# Integration design

Every outside service sits behind a small interface with a local or simulated implementation.
A real provider replaces the implementation, not its callers. **No real provider is connected.**

| Concern | Where | Today | To connect a real one |
|---|---|---|---|
| Tracking events | `app/tracking` (`EventIn`, `ingest`) | Simulator | Translate the carrier's events into `EventIn`; dedupe is by source and external ID |
| Carrier support case | `app/operations/adapters.py` `CarrierDesk` | Invents a case number | Implement `open_case`; make it idempotent |
| Customer messages | `adapters.py` `Messenger` | Sends nothing | Implement `send` with an email or SMS provider |
| Carrier booking | `reassign_carrier` action | Changes our record only | Add a booking adapter called from the action |
| Document reading | `app/documents/extraction.py` | Understands only the sample files | Return the same fields and confidences from an OCR or model service |
| Malware scanning | `app/documents/files.py` | Rejects only the antivirus test file | Connect a scanner before accepting outside files |
| File storage | `files.py` | Local disk | Object storage with the same functions |
| Assistant planner | `app/assistant/llm_planner.py` | Rules; Claude optional | Set `ASSISTANT_PLANNER=claude` |
| Map tiles | Web | OpenStreetMap | `NEXT_PUBLIC_MAP_TILE_URL` |

A real adapter needs a timeout, a safe retry (the same request twice must not act twice), and a
failure that leaves the action marked `failed` with a reason a person can read. External actions
run inside the approval transaction today; a slow or unreliable provider should move to the
worker's queue.
