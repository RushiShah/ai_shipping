import csv
import io
import threading

from sqlalchemy import select

from app.carriers.models import Carrier
from app.db import SessionLocal, set_context
from app.documents import samples
from app.shipments.models import Shipment
from tests import factories
from tests.helpers import API, code, login
from tests.invoice_helpers import (
    URL,
    confirm,
    freight_uploaded,
    priced_shipment,
    review_act,
    sent,
    use_sample,
)
from tests.shipment_helpers import Ctx
from tests.test_invoice_review import ok

FINANCE = "finance@example.com"


def as_user(ctx, email):
    ctx.client.cookies.clear()
    login(ctx.client, email)


def invoice(ctx, monkeypatch, number, *amounts, tax="0", loose=None) -> dict:
    """Uploaded by the admin, confirmed by finance, for the shipment NTC000000001."""
    charges = [samples.charge(f"c{i}", "s1", "Freight", a) for i, a in enumerate(amounts)]
    if loose:
        charges.append(samples.charge("loose", None, "Handling", loose))
    data = samples.freight_invoice(
        number,
        [samples.billed_shipment("s1", "NTC000000001", "100")],
        charges,
        tax=tax,
        total=str(sum(float(c["amount"]) for c in charges) + float(tax)),
    )
    use_sample(monkeypatch, f"{number}.pdf", data)
    invoice_id = freight_uploaded(ctx, f"{number}.pdf")
    as_user(ctx, FINANCE)
    out = confirm(ctx.client, invoice_id)
    as_user(ctx, "admin@example.com")
    return out


def decided(ctx, found, action="approve", note="checked") -> dict:
    as_user(ctx, FINANCE)
    for flag in found["flags"]:
        url = f"flags/{flag['id']}"
        found = ok(review_act(ctx.client, found, url, judgement="valid", note=note))
    found = ok(review_act(ctx.client, found, "recommend", action=action, note=note))
    as_user(ctx, "admin@example.com")
    return ok(review_act(ctx.client, found, "decide"))


def actual(ctx, shipment) -> list[str]:
    return [c["amount"] for c in ctx.get(shipment)["costs"] if c["kind"] == "actual"]


def save_costs(ctx, shipment, costs) -> None:
    body = {"version": ctx.get(shipment)["version"], "costs": costs}
    ok(ctx.client.put(f"{API}/shipments/{shipment['id']}/costs", json=body))


def setup(ctx):
    factories.make_user(ctx.org, "finance", email=FINANCE)
    return priced_shipment(ctx)


def test_approval_records_actual_without_tax(ctx, monkeypatch):
    shipment = setup(ctx)
    first = invoice(ctx, monkeypatch, "A-1", "400.00", tax="72.00", loose="15.00")
    assert actual(ctx, shipment) == []
    decided(ctx, first)
    assert actual(ctx, shipment) == ["400.00"]  # no tax, no charge on the whole invoice


def test_second_approved_invoice_adds(ctx, monkeypatch):
    shipment = setup(ctx)
    decided(ctx, invoice(ctx, monkeypatch, "A-1", "400.00"))
    decided(ctx, invoice(ctx, monkeypatch, "A-2", "100.00"))
    assert actual(ctx, shipment) == ["500.00"]


def test_disputed_records_nothing(ctx, monkeypatch):
    shipment = setup(ctx)
    decided(ctx, invoice(ctx, monkeypatch, "A-1", "900.00"), "dispute")
    assert actual(ctx, shipment) == []


def test_person_entered_actual_is_kept(ctx, monkeypatch):
    shipment = setup(ctx)
    costs = [{"kind": "actual", "amount": "123.00", "currency": "USD"}]
    save_costs(ctx, shipment, costs)
    decided(ctx, invoice(ctx, monkeypatch, "A-1", "400.00"))
    assert actual(ctx, shipment) == ["123.00"]


def test_resaving_costs_keeps_invoice_source(ctx, monkeypatch):
    shipment = setup(ctx)
    decided(ctx, invoice(ctx, monkeypatch, "A-1", "400.00"))
    same = [{"kind": "actual", "amount": "400.00", "currency": "USD"}]
    save_costs(ctx, shipment, same)
    decided(ctx, invoice(ctx, monkeypatch, "A-2", "100.00"))
    assert actual(ctx, shipment) == ["500.00"]

    changed = [{"kind": "actual", "amount": "480.00", "currency": "USD"}]
    save_costs(ctx, shipment, changed)
    decided(ctx, invoice(ctx, monkeypatch, "A-3", "50.00"))
    assert actual(ctx, shipment) == ["480.00"]


def test_list_filters_and_flag_count(ctx, monkeypatch):
    setup(ctx)
    flagged = invoice(ctx, monkeypatch, "A-1", "900.00")
    waiting = sent(ctx.client, samples.build("freight-invoice-clean.pdf"))

    listed = ok(ctx.client.get(URL))
    assert listed["total"] == 2
    newest, older = listed["items"]
    assert (newest["id"], newest["status"], newest["flag_count"]) == (waiting, "queued", 0)
    assert (older["invoice_number"], older["carrier_name"], older["total"]) == (
        "A-1",
        samples.CARRIER,
        "900.00",
    )
    assert (older["status"], older["flag_count"]) == ("in_review", 1)

    def ids(**params):
        return [row["id"] for row in ok(ctx.client.get(URL, params=params))["items"]]

    assert ids(status="in_review") == [flagged["id"]]
    assert ids(status="queued") == [waiting]
    assert ids(carrier_id=flagged["carrier"]["id"]) == [flagged["id"]]


def test_export_escapes_formulas(ctx, monkeypatch):
    setup(ctx)
    found = invoice(ctx, monkeypatch, "A-1", "900.00")
    flag = found["flags"][0]["id"]
    url = f"flags/{flag}"
    ok(review_act(ctx.client, found, url, judgement="valid", note="=1+1"))
    response = ctx.client.get(f"{URL}/export.csv")
    assert response.headers["content-type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))
    assert rows[0][:5] == ["invoice number", "carrier", "status", "shipment", "flag"]
    assert rows[1] == [
        "A-1",
        samples.CARRIER,
        "in_review",
        "REF-NTC000000001",
        "freight_above",
        "900.00",
        "500.00",
        "USD",
        "valid",
        "'=1+1",
    ]


def test_shipment_invoices_and_access(ctx, monkeypatch):
    shipment = setup(ctx)
    found = invoice(ctx, monkeypatch, "A-1", "400.00", "20.00", loose="15.00")
    url = f"{API}/shipments/{shipment['id']}/invoices"
    assert ok(ctx.client.get(url)) == [
        {
            "id": found["id"],
            "invoice_number": "A-1",
            "status": "in_review",
            "amount": "420.00",
            "currency": "USD",
        }
    ]
    factories.limit_to_projects(ctx.org, FINANCE, [ctx.project])
    as_user(ctx, FINANCE)
    assert ctx.client.get(url).status_code == 403

    other = factories.make_org("Org B")
    factories.make_user(other, "org_admin", email="b@example.com")
    as_user(ctx, "b@example.com")
    assert ctx.client.get(url).status_code == 404
    theirs = Ctx(ctx.client, other).create()
    assert ok(ctx.client.get(f"{API}/shipments/{theirs['id']}/invoices")) == []


def test_costs_saved_from_a_stale_page_are_refused(ctx, monkeypatch):
    shipment = setup(ctx)
    url = f"{API}/shipments/{shipment['id']}/costs"
    stale = ctx.get(shipment)
    decided(ctx, invoice(ctx, monkeypatch, "A-1", "400.00"))
    # adding a quoted cost from the old page would delete the actual recorded since
    quoted = {"kind": "quoted", "amount": "390.00", "currency": "USD"}
    refused = ctx.client.put(url, json={"version": stale["version"], "costs": [quoted]})
    assert code(refused) == "version_conflict"
    assert actual(ctx, shipment) == ["400.00"]

    # saving the old actual back after it moved would take it away from the invoices
    old = ctx.get(shipment)
    decided(ctx, invoice(ctx, monkeypatch, "A-2", "100.00"))
    refused = ctx.client.put(url, json={"version": old["version"], "costs": old["costs"]})
    assert code(refused) == "version_conflict"
    decided(ctx, invoice(ctx, monkeypatch, "A-3", "10.00"))
    assert actual(ctx, shipment) == ["510.00"]


def test_approving_does_not_wait_for_rows_that_only_point_at_these(ctx, monkeypatch):
    """A match inserting a row about this carrier or shipment holds KEY SHARE on it."""
    shipment = setup(ctx)
    found = invoice(ctx, monkeypatch, "A-1", "400.00")
    result = []
    with SessionLocal() as db:
        set_context(db, org_id=ctx.org.id)
        for model, row_id in (
            (Carrier, found["carrier"]["id"]),
            (Shipment, shipment["id"]),
        ):
            db.scalar(
                select(model.id)
                .where(model.id == row_id)
                .with_for_update(read=True, key_share=True)
            )
        approve = threading.Thread(target=lambda: result.append(decided(ctx, found)))
        approve.start()
        approve.join(15)
        waited = approve.is_alive()
        db.rollback()
    approve.join(15)
    assert not waited and result and result[0]["status"] == "approved"
