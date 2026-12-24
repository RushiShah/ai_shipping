# Phase 4A design: Carrier rates, performance and comparison

Status: awaiting approval. Source: PRD §5.5, Journey 3 (steps 1–5), and the rate card and shipment cost items of the Phase 4 list.

Items marked **(my call)** were not discussed. Please check them.

## 1. Intent

Operations and finance users should see what each carrier costs and how well it performs on a route, and get an explained suggestion for a shipment. It also lays the price basis that invoice checking (Phase 4B) will judge charges against.

**Done when:** a user can compare carrier options for a route using seeded data and see why one is suggested.

**Goals**

- Rate cards per carrier service and route.
- A price for each shipment that can be reproduced later.
- Performance figures that trace back to shipments.
- A comparison that shows its data, its criteria and what is missing.

**Not in this phase:** freight invoices (4B), live carrier rates, booking or switching carriers (Phase 6), currency conversion, postcode zones, containers, pallets, a real AI model.

**Would make it a failure**

- A price or figure nobody can trace.
- A suggestion built on too little data without saying so.
- Seeded rates that look like live quotes.
- Figures that include another organization's, or a hidden project's, shipments.

## 2. Constraints

- Existing stack and patterns, no external services. Forced row-level security on new tables. Tests first.
- Money is calculated with exact decimals, rounded half up to 2 places per charge line, by fixed rules only.

## 3. Approaches

| Approach | Gains | Costs |
|---|---|---|
| Calculate on request, save nothing | Smallest | No record of the expected price once a shipment changes |
| **Calculate on request, save the price used per shipment** (chosen) | Every amount reproducible; a firm basis for invoice checks | One more record; needs recalculation rules |
| Pre-computed performance summaries | Fast on very large histories | Stale figures, more to build and secure, not needed at this size |

You chose the second, carriers before invoices, and "freight basics" rate cards over a base-plus-per-kg price (too crude for invoice checks) and full zone/container pricing (too much for demo data).

## 4. Rate cards

One card: carrier service, origin country, destination country **(my call: a route is a country pair)**, currency, valid from and to, minimum charge, volume divisor, weight bands (up to N kg, price per kg; the last band open-ended) and surcharges.

- Periods for the same service and route cannot overlap.
- A surcharge is a percentage of freight or a fixed amount, and is either **always** charged or **only if it applies** (for example remote delivery). Only "always" surcharges are in the expected price; the others are recorded as agreed, for 4B **(my call)**.
- Added on the carrier's page or by CSV import: all or nothing, with errors by row.
- A card that has priced a shipment cannot be edited or deleted. Its end date can still be moved, not earlier than the last date it priced, so a newer card can take over. A service or carrier with such cards can be deactivated but not deleted.

## 5. Pricing rules

1. **Weight:** total actual weight (lb converted to kg) or total volume weight (length × width × height in cm ÷ divisor), whichever is greater. Packages without dimensions count by actual weight only, and the price says so. Default divisors **(my call)**: parcel and air 5000, road 3000, ocean 1000.
2. **Freight:** the whole chargeable weight at the rate of the band it falls in, then raised to the minimum charge if lower **(my call: not tiered)**.
3. **Surcharges:** each "always" surcharge on its own line. Percentages apply to the freight line.
4. **Card:** the one valid on the planned pickup date, or today if there is none.

## 6. Saved shipment price

Stored: card, date used, each package's figures, chargeable weight, every charge line, total, currency, when and why.

- Saved automatically while the shipment has not been picked up, whenever its service, route, packages or pickup date change. Frozen from pickup.
- A **Recalculate** button (shipment update permission) adds a new one at any time. Old ones are kept.
- When no price is possible, the shipment says why: no carrier service, no packages, or no rate card.
- Shown under Costs as **Expected from rate card**. It never overwrites the quoted, estimated or actual costs people enter.

## 7. Performance

A new **Performance** view under Carriers. Per carrier or service, filtered by route, mode, service and pickup date (default: last 12 months).

| Figure | Definition |
|---|---|
| On-time rate | Delivered by the due date, as on the dashboard today |
| Average transit | Days from pickup to delivery, delivered shipments |
| Delay rate | Ever marked delayed, or delivered late |
| Exception rate | Ever exception, damaged or lost |
| Average cost | Mean actual cost per shipment, per currency |

- Each figure shows how many shipments it rests on and opens them. Under 10 it reads **Not enough data** **(my call)**.
- Only shipments the viewer may see are counted, so project-limited users see figures for their projects.
- **Change:** each rate is compared with the previous period of the same length, for example "On-time fell from 91% to 78%".
- **Underperforming:** a route is flagged when a carrier's on-time rate is at least 10 points below all carriers together on that route and mode, both on 10 or more deliveries **(my call)**.

## 8. Comparison

Start from a shipment, or enter route, mode, weight, dimensions (optional) and pickup date.

- Options: services of active carriers, matching the mode, with a card valid on the date. Services with no card are listed as "No rate on file".
- Shown: price and its charge lines, committed transit days, on-time rate on that route with its count, and whether it meets an optional "must arrive by" date (pickup + transit days).
- **Priority:** cost, speed or reliability. The organization sets a default (administrator); the user can switch. One priority with tie-breaks, not a weighted score, so it can be explained **(my call)**: cost → price, then transit; speed → transit, then price; reliability → on-time, then price, options without enough data last.
- **No suggestion** when no option has the figure the priority needs, or none meets the arrival date.
- Options in different currencies are listed but not ranked against each other. The suggestion uses the currency with the most options **(my call)**.
- The "why" is written from fixed sentence templates: what won, what it gives up against the next option, and what data is missing.
- It only advises. Changing carrier stays the ordinary shipment edit.

## 9. Demo data

- Invented rate cards for every seeded service on the demo routes, labelled **Demo rates** on every screen that uses them.
- Seeded shipments are concentrated on a few busy routes, so at least one route per mode has two services with 10 or more deliveries. Otherwise every comparison would read "Not enough data".
- Seeded quoted and actual costs come from the rate cards, with some actual costs above expected.

## 10. Access

View rates, performance and comparisons: carrier view (plus shipment view for shipment figures). Manage rate cards: carrier update. Recalculate a price: shipment update. Default priority: organization update. No new permissions **(my call)**.

## 11. Testing

- Pricing rules as plain unit tests with exact amounts: band edges, minimum, volume weight, pounds, surcharges, rounding, card dates.
- Each figure's definition against hand-built shipments, including the 10-shipment line.
- Tenant and project isolation for every new read.
- One browser test: add a rate card, compare for a shipment, open the shipments behind a figure.

## 12. Left to the builder

Table and column names, API shapes, CSV column layout, page layout, and the demo routes, rates and shipment counts.
