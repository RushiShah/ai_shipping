# Phase 4B design: Freight invoice checking

Status: awaiting approval. Source: PRD §5.6, Journey 4 and the invoice items of the Phase 4 list.
Builds on Phase 4A (rate cards and saved shipment prices) and Phase 2 (documents).

Items marked **(my call)** were not discussed. Please check them.

## 1. Intent

Finance users should be able to see whether a carrier's bill matches what was agreed, investigate
what does not, and have a second person sign it off.

**Done when:** using seeded data, a user can open a freight invoice, see each discrepancy next to
the line and the figure it was compared with, judge it, and recommend approval or dispute, and a
different person can decide.

**Goals**

- Invoices that cover one or many shipments.
- Deterministic checks whose amounts can be reproduced later.
- A record of who judged, recommended and decided what.

**Not in this phase:** payment or sending anything to carriers, the general exception queue and
approval policies (Phase 6), real document reading or AI, tax checking, currency conversion,
credit notes and negative amounts, cost-trend summaries and savings estimates (Phase 5),
matching one bill line across several shipments.

**Would make it a failure**

- A flag that cannot be traced to an invoice line and a comparison figure.
- Presenting a flag as proof that the carrier is wrong.
- One person both preparing and approving an invoice.
- A flag that changes or disappears after someone judged it, without the old one being kept.
- Figures from another organization.

## 2. Constraints

- Existing stack and patterns, no external services. Forced row-level security on new tables.
  Tests first.
- Money is exact decimal, rounded half up to 2 places per line, by fixed rules only.
- Simulated reading and explanations are labelled as simulated.

## 3. Approaches

| Approach | Gains | Costs |
|---|---|---|
| **Freight invoice as a third document type** (chosen) | Reuses upload, file safety, background reading, retries and correction | Documents are grouped in sets for creating shipments; invoices need to sit outside that |
| Separate invoice module with its own upload | Built purely for invoices | A second copy of upload and processing to secure and maintain |
| Document type, flags worked out on every view | Less stored, always current | A judged flag can change; an approval cannot show what it was based on |

You chose the first. You also chose many shipments per invoice, and a second person to approve.

## 4. Upload and reading

- A **Freight invoices** screen has its own upload (PDF or image, existing limits). These files do
  not appear on the Documents screens, do not form sets and cannot create a shipment. A file
  cannot be switched between freight invoice and the other document types.
- **Read fields.** Header: invoice number\*, invoice date\*, carrier name\*, currency\*, tax amount,
  total\*. One section per shipment: tracking number, your reference, billed weight and unit, and
  charge lines (name\*, amount\*, and whether it is freight or a surcharge). Charges not tied to any shipment are their own section.
  `*` is mandatory.
- Correction, doubtful-field checks, history, retry and entry by hand work as for other documents.
- **Confirm** turns it into an invoice record with its matches and flags. The carrier is matched by
  name or code; if that fails, the user picks it before confirming.
- Uploading the same file again is reported as a duplicate, as today.
- An invoice can be deleted until it has been approved or disputed **(my call)**.

## 5. Matching

Each shipment section is matched, in order, by tracking number among the invoice carrier's
shipments, then by your reference. A match to another carrier's shipment is made and flagged.
A reviewer can set or clear a match by hand, which reruns the checks. Deleted shipments never
match; a cancelled one matches and is flagged **(my call)**.

## 6. Checks

The expected figures are the shipment's current saved price (Phase 4A), which is frozen from
pickup. Each flag stores the invoice line, the billed figure, the expected figure and the saved
price used, with a fixed-template sentence saying why. Lines of the same charge for one
shipment are added together before they are compared.

| Flag | When |
|---|---|
| Duplicate invoice | Same carrier and invoice number as another invoice |
| Repeated line | Same charge and amount twice in one section |
| Already billed | This shipment and charge appear on another invoice that is not disputed |
| No matching shipment | Nothing matched |
| Wrong carrier / cancelled | As in §5 |
| Freight above expected | By more than the tolerance |
| Weight above expected | Billed weight over chargeable weight by more than 1% |
| Surcharge above expected | By more than the tolerance |
| Surcharge not on rate card | No surcharge of that name |
| Confirm it applies | An "only if it applies" surcharge is billed |
| Not tied to a shipment | A charge outside any shipment section |
| Total does not add up | Lines plus tax differ from the total by more than the tolerance |
| Can't check | No saved price, or a different currency |

- **Tolerance:** 1.00 in the invoice currency; an organization administrator can change it.
- **Surcharge names** match ignoring case, punctuation and the word "surcharge" **(my call)**.
  A reviewer can correct a line's name.
- Lower charges, missing expected charges and tax are shown but not flagged.

## 7. Review and approval

```text
In review -> Recommended (approve or dispute) -> Approved or Disputed
     ^------------- sent back with a note -----------|
```

- A reviewer marks each flag **valid**, **invalid** or **needs information**, with a note.
- To recommend, every flag must be judged. **Approve** cannot be recommended while one needs
  information, and needs a note if any flag is valid. **Dispute** needs a valid flag or a note.
- The approver confirms the recommendation or sends it back.
- **The approver must be a different person:** someone who corrected, confirmed, judged or
  recommended this invoice cannot decide it. Only uploading it is allowed **(my call)**.
- **Recheck** reruns the checks (for example after a price was recalculated or the tolerance
  changed). Judgements carry over only to identical flags. Old results are kept. A recheck, a
  correction or a changed match returns the invoice to In review. An approved or disputed invoice
  is frozen **(my call)**.
- A disputed invoice offers a plain summary of the valid flags to copy or download.

## 8. Effect on shipments

- A shipment shows the invoices that bill it, with their status.
- On approval, the billed amount (without tax) is recorded as the shipment's **actual cost**. A
  later approved invoice for the same shipment and currency adds to it. A figure a person entered
  is never changed **(my call)**.

## 9. Screens

```text
Invoice NS-2291 · Northstar Road · USD 4,812.00 · In review · 3 flags     [Simulated reading]

SHP-00041   billed 735.00   expected 694.00   +41.00
  ! Fuel surcharge 96.00, expected 72.00          ( ) valid ( ) invalid ( ) needs info  note
  ! Waiting charge 17.00, not on the rate card    ...
SHP-00057   billed 512.00   expected 512.00   OK
AWB 7781    billed 120.00
  ! No matching shipment                          [Choose shipment]

[Recheck]                                  Recommend: [Approve] [Dispute]
```

- A list of invoices with carrier, total, status, flag count and filters, and a CSV export of
  flags and judgements.

## 10. Access

New permissions: invoices **view**, **create** (upload), **update** (correct, match, judge,
recommend) and **approve**.

| Role | Gets |
|---|---|
| Finance | view, create, update |
| Organization Administrator | all, including approve |
| Operations Manager | view **(my call)** |
| Others | none |

An invoice can bill shipments from several projects, so invoices are only available to people
with access to **all projects**. Project-limited users see none **(my call)**. Existing
organizations get the new permissions on their built-in roles.

## 11. Demo data

Seeded invoices for Northwind in each state, together covering every flag, plus sample PDF files
to upload (a clean one and one with problems) that the simulated reader recognises. They bill
fixed demo shipments, so they keep matching after a reset.

## 12. Testing

- Each check as plain tests with exact amounts, including the tolerance edges.
- Matching, rechecking and carried-over judgements against the database.
- Every approval rule, including the different-person rule.
- Tenant, permission and all-projects rules on every new read and write.
- One browser test: upload a sample, review its flags, recommend, approve as a second user.

## 13. Left to the builder

Table and column names, API shapes, page layout, explanation wording and demo figures.
