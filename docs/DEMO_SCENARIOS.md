# Demo walkthrough

All data is invented. Sign in with the accounts in the [README](../README.md).

To start from a clean state: sign in as `org_admin@northwind.example`, and on the Control Tower
choose **Reset demo data** and confirm. This replaces the demo organization's shipments,
carriers and documents.

## 1. What is happening?

On the Control Tower, read the tiles, then filter by mode or destination. Click **Delayed** to
open exactly those shipments.

## 2. What happened to this shipment?

Open one of them. The timeline shows each event with its time, place and source.

## 3. Things move

Back on the Control Tower, choose **Simulate tracking events**. Recent events marked
"Simulator" appear and the figures update.

## 4. Manage a shipment

As `operator@northwind.example`, choose **Shipments → New shipment**, complete the three
steps, then move it through Ready for dispatch and Booked. Add a note and a quoted cost.

## 5. Bulk import

**Shipments → Import CSV**: download the template, fill a few rows (project "India Exports",
carrier code such as `MRD`), check the file, then import.

## 6. Control

As `viewer@northwind.example` the same screens are read-only. As the administrator, open
**Audit log** to see who did what.

## 7. Documents to shipment

As `operator@northwind.example`, open **Documents**. The demo data holds a confirmed pair, a
pair that disagrees and a failed file. Or upload the matching pair from `samples/documents`,
confirm both, and choose **Create shipment**. With `low-confidence-invoice.pdf`, Confirm stays
off until the doubtful fields are edited or ticked. The reading worker must be running.

## Not in this release

Delay-risk scoring, carrier comparison, invoice checks, approvals and the AI
Command Center.
