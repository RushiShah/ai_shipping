# Phase 3 design: Tracking and delay risk

Status: awaiting approval. Source: PRD §5.4, Journey 2 (steps 1–3) and the Phase 3 list.

Items marked **(my call)** were not discussed. Please check them.

## 1. Intent

Operations users should see which shipments are likely to arrive late, why, and on what evidence, early enough to act.

**Done when:** a simulated shipment can become at risk, with an explained finding and linked evidence (PRD exit criterion).

**Goals**

- Simulated carrier events arrive through a carrier adapter.
- Spot missed steps and shipments that have gone quiet.
- Explain every risk finding and keep a history of it.
- Compare past warnings with what actually happened.

**Not in this phase:** machine learning, real carrier connections or webhook endpoints, notifications, exceptions and approvals, AI agents, route history, map changes.

**Would make it a failure**

- A warning that cannot say why.
- A prediction that reads like a carrier promise.
- "No recent update" presented as "delayed".
- Any result crossing organizations or projects.

## 2. Constraints

- Existing stack and patterns. No new services and no AI or external API.
- Events keep entering only through `tracking.ingest`, with its duplicate protection.
- Forced row-level security on every new table. Tests come first.
- All data is invented. We make no accuracy claim.

## 3. Approaches

| Approach | Gains | Costs |
|---|---|---|
| Calculate when a page opens | Smallest, never out of date | No history, so warnings cannot be checked against outcomes |
| **Check on each change, plus a regular sweep** (chosen) | Reacts at once, keeps history, catches silence | Two triggers; the background worker needs limited new access |
| Regular sweep only | One trigger | Risk shown can be wrong until the next run |

You chose the second. You also chose the carrier service's transit days as the source of the expected timeline, over route history (meaningless on invented data) and per-shipment editing (more screens).

## 4. Expected timeline

Calculated from the shipment and its carrier service, not stored as its own table.

Start date = the actual pickup date, or the planned pickup date before pickup. `T` = transit days.

| Step | Due by end of (UTC) | Met by |
|---|---|---|
| Picked up | planned pickup | pickup |
| On the way | start + 1 day | in transit or any later step |
| Halfway **(my call)**, only if `T` ≥ 3 | start + ⌈T/2⌉ days | reaching a facility, customs or any later step |
| Delivered | start + `T` days | delivery |

Without a carrier service or a pickup date there is no timeline. The check then uses only the estimated delivery date and reports lower confidence.

## 5. Stale tracking

A shipment that has been picked up and is not finished is **stale** when its newest event is older than a limit. Age is measured from the carrier's event time.

Defaults **(my call)**: parcel 24 h, road 48 h, air 24 h, ocean 120 h. An organization administrator can change them.

Stale is its own label. It never makes a shipment "Delayed".

## 6. Risk rules

Fixed rules, each adding points **(my call on all values)**:

| Factor | Points |
|---|---|
| A timeline step is overdue (count once, the worst) | 40 |
| Status is customs hold, delivery attempted or exception | 40 |
| Tracking is stale | 30 |
| Not yet picked up and estimated delivery within 2 days (today's rule) | 30 |
| At a facility or in customs for more than 2 days | 20 |
| This carrier delivered under 70% on time (at least 10 deliveries) | 10 |

- **Level:** High from 60, Medium from 30, otherwise Low. **At risk** = Medium or High.
- **Delayed** keeps today's meaning (marked delayed, or estimate passed) and is shown instead of "At risk".
- **Confidence:** High when there is a carrier timeline and tracking is fresh; Medium when one of the two is missing; Low when both are. Before pickup, tracking counts as fresh.
- **Possible arrival window:** only when a step is overdue and a timeline exists. From the current estimated delivery (or today, if later) to that date plus the days overdue; left out if that range has already passed (changed after review). Labelled "Estimate, not a carrier commitment". It never overwrites the carrier's estimate.
- Finished shipments have no current risk.

**This departs from the PRD:** it asks for a probability of late delivery. I show a level and the factors instead, because a percentage from hand-set rules on invented data would look more exact than it is. A real probability can come with a model trained on real history.

## 7. What is stored

- **Risk assessments:** shipment, time, level, score, confidence, factors, possible window, basis (transit days, start date, last event time) and trigger. Each factor has a plain sentence and its evidence: the event, the overdue step and due date, or the carrier figures.
- A new row is written only when the level or factors change. A sentence that only counts up ("2 days overdue" to "3 days") is not a change on its own, so the current figure is worked out when shown.
- The shipment also holds its current level and last-checked time, for filtering. Updating them does not raise the shipment's edit version, so it cannot cause "someone else changed this" errors.
- Assessments are never edited. They are the record, so they are not copied into the audit log.

## 8. When checks run

1. **On change:** after an applied or new event, and after an edit to pickup date, estimate or carrier service. Same database transaction. A duplicate event does nothing. Bulk jobs (seeding, simulation) may check once at the end.
2. **Sweep:** every 15 minutes per organization, inside the existing background worker.

The sweep uses the same pattern as the document queue: a small schedule table with one row per organization is the only new thing the worker can see across organizations. It then takes on that organization's context. It may read what a check needs, add assessments, and update only the risk columns of a shipment. It locks shipments in small batches, the same lock that event intake takes. Migrating schedules every organization immediately.

A failed check is logged without shipment contents and retried at the next sweep. It must not reject the incoming event.

## 9. Carrier adapter

An interface that returns a carrier's events in a common shape and translates carrier codes into our event codes. An unknown code is kept as information, with the original payload, and changes no status.

One implementation: the simulator. It uses invented carrier-specific codes so translation is really exercised. It stays deterministic and demo-only, and now also leaves some shipments quiet or behind schedule. Each simulation run ends with a risk check, and seeded data includes quiet and overdue shipments, so the feature is visible without waiting days.

## 10. Screens

- **Risk page** (new): at-risk and stale shipments, highest first. Level, main reason, last update with its source and time, confidence. Filters for level and stale.
- **Shipment page:** a risk card with all factors, window and confidence; each factor links to its evidence. The timeline shows expected steps (done, due, missed) among the events, with event time, received time and source. Past assessments are listed.
- **Dashboard and shipment list:** "At risk" uses the new levels; a stale count and label are added.
- **Warning record** (on the Risk page): of finished shipments, how many warnings preceded a late delivery, how many late ones had no warning, and typical days of notice. Outcomes come from delivery events, including ones entered by hand. Shown with a note that the data is simulated.

Access follows existing shipment permissions and project limits **(my call)**. No new permission; changing stale limits needs organization administrator rights.

## 11. Testing

- Rules and timeline as plain unit tests with fixed dates, including month ends and missing data.
- Duplicate and out-of-order events.
- Tenant and project isolation, including what the worker role can and cannot read or write.
- Event intake and sweep running on the same shipment.
- One browser test: simulate, open the Risk page, open a finding and follow its evidence.

## 12. Left to the builder

Table and column names, API shapes, page layout, sweep batch size, and the simulator's mix of quiet and late shipments.
