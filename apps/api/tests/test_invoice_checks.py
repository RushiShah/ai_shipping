import threading
from uuid import UUID

from sqlalchemy import select

from app.db import SessionLocal, set_context
from app.documents import samples
from app.invoices import service as invoices
from app.invoices.models import FreightFlag, FreightInvoice
from tests import factories
from tests.helpers import API, code, login
from tests.invoice_helpers import (
    CLEAN,
    PROBLEMS,
    URL,
    act,
    confirm,
    fetched,
    freight_uploaded,
    kinds,
    priced_shipment,
    review_act,
    test_carrier,
    use_sample,
)
from tests.shipment_helpers import Ctx


def data(number="NTC-2001", tracking="NTC000000001", amount="500.00", **changes) -> dict:
    """One shipment, freight only: matches the agreed price unless told otherwise."""
    return {
        **samples.freight_invoice(
            number,
            [samples.billed_shipment("s1", tracking, "100")],
            [samples.charge("c1", "s1", "Freight", amount)],
            tax="0",
            total=amount,
        ),
        **changes,
    }


def confirmed_sample(ctx, monkeypatch, name, **values) -> dict:
    use_sample(monkeypatch, name, data(**values))
    return confirm(ctx.client, freight_uploaded(ctx, name))


def judge(ctx, invoice, judgement="invalid") -> None:
    with SessionLocal() as db:
        set_context(db, org_id=ctx.org.id)
        for flag in db.scalars(select(FreightFlag)):
            flag.judgement = judgement
        db.commit()


def test_confirm_clean_invoice_has_no_flags(ctx):
    shipment = priced_shipment(ctx)
    invoice = confirm(ctx.client, freight_uploaded(ctx, CLEAN))
    assert invoice["status"] == "in_review" and invoice["flags"] == []
    assert invoice["carrier"]["name"] == samples.CARRIER
    [section] = invoice["sections"]
    assert section["shipment"]["id"] == shipment["id"]
    assert (section["billed"], section["expected"], section["difference"]) == (
        "550.00",
        "550.00",
        "0.00",
    )


def test_problem_invoice_flags(ctx):
    priced_shipment(ctx, "NTC000000002")
    invoice = confirm(ctx.client, freight_uploaded(ctx, PROBLEMS))
    assert kinds(invoice) == {
        "total_mismatch",
        "weight_above",
        "freight_above",
        "surcharge_unknown",
        "surcharge_confirm",
        "not_tied",
    }
    assert [line["name"] for line in invoice["loose"]] == ["Handling"]


def test_confirm_needs_complete_fields(ctx, monkeypatch):
    test_carrier(ctx)
    use_sample(monkeypatch, "partial.pdf", data(total=None))
    invoice = fetched(ctx.client, freight_uploaded(ctx, "partial.pdf"))
    assert code(act(ctx.client, invoice, "confirm")) == "incomplete"


def test_unknown_carrier_must_be_chosen(ctx, monkeypatch):
    carrier, _ = test_carrier(ctx)
    use_sample(monkeypatch, "stranger.pdf", data(carrier_name="Nobody Freight"))
    invoice = fetched(ctx.client, freight_uploaded(ctx, "stranger.pdf"))
    refused = act(ctx.client, invoice, "confirm")
    assert refused.status_code == 422 and code(refused) == "carrier_required"
    assert confirm(ctx.client, invoice["id"], carrier_id=carrier["id"])["carrier"]


def test_matching_order(ctx, monkeypatch):
    by_tracking = priced_shipment(ctx)
    by_reference = priced_shipment(ctx, "OTHER-1", reference="REF-9")
    section = {**samples.billed_shipment("s1", "ntc000000001", "100"), "reference": "REF-9"}
    values = {"shipments": [section]}
    invoice = confirmed_sample(ctx, monkeypatch, "a.pdf", **values)
    assert invoice["sections"][0]["shipment"]["id"] == by_tracking["id"]

    assert ctx.client.delete(f"{API}/shipments/{by_tracking['id']}").status_code == 204
    invoice = review_act(ctx.client, invoice, "recheck").json()
    assert invoice["sections"][0]["shipment"]["id"] == by_reference["id"]


def test_another_carriers_shipment_matches_and_is_flagged(ctx, monkeypatch):
    test_carrier(ctx)
    other = ctx.client.post(
        f"{API}/carriers", json={"name": "Elsewhere", "code": "ELS", "modes": ["road"]}
    ).json()
    theirs = ctx.create(tracking_number="NTC000000001", carrier_id=other["id"])
    invoice = confirmed_sample(ctx, monkeypatch, "a.pdf")
    assert invoice["sections"][0]["shipment"]["id"] == theirs["id"]
    assert "wrong_carrier" in kinds(invoice)


def test_two_shipments_with_one_tracking_number_are_not_guessed(ctx, monkeypatch):
    priced_shipment(ctx)
    priced_shipment(ctx, reference="TWIN")
    invoice = confirmed_sample(ctx, monkeypatch, "a.pdf")
    assert invoice["sections"][0]["shipment"] is None
    [flag] = invoice["flags"]
    assert flag["kind"] == "no_shipment" and "More than one" in flag["message"]


def test_manual_match_reruns_and_survives_reconfirm(ctx, monkeypatch, client):
    shipment = priced_shipment(ctx)
    invoice = confirmed_sample(ctx, monkeypatch, "a.pdf", tracking="UNKNOWN")
    assert kinds(invoice) == {"no_shipment"}
    url = "sections/s1/match"
    matched = review_act(ctx.client, invoice, url, shipment_id=shipment["id"]).json()
    assert matched["sections"][0]["shipment"]["id"] == shipment["id"] and matched["flags"] == []

    corrected = {**matched["data"], "invoice_number": "NTC-9"}
    act(ctx.client, matched, "edit", data=corrected, checked=[])
    again = confirm(ctx.client, matched["id"])
    assert again["sections"][0]["shipment"]["id"] == shipment["id"]

    cleared = review_act(ctx.client, again, url, shipment_id=None).json()
    assert cleared["sections"][0]["shipment"] is None

    other = factories.make_org("Org B")
    factories.make_user(other, "org_admin", email="b@example.com")
    ctx.client.cookies.clear()
    login(ctx.client, "b@example.com")
    theirs = Ctx(ctx.client, other).create()
    ctx.client.cookies.clear()
    login(ctx.client, "admin@example.com")
    refused = review_act(ctx.client, cleared, url, shipment_id=theirs["id"])
    assert refused.status_code == 404


def test_correction_returns_to_review_and_judgement_carries(ctx, monkeypatch):
    priced_shipment(ctx)
    invoice = confirmed_sample(ctx, monkeypatch, "a.pdf", amount="600.00")
    assert kinds(invoice) == {"freight_above"}
    judge(ctx, invoice)
    rechecked = review_act(ctx.client, invoice, "recheck").json()
    assert rechecked["flags"][0]["judgement"] == "invalid"

    charges = [samples.charge("c1", "s1", "Freight", "700.00")]
    corrected = {**rechecked["data"], "charges": charges, "total": "700.00"}
    edited = act(ctx.client, rechecked, "edit", data=corrected, checked=[]).json()
    assert edited["status"] == "needs_review"
    assert edited["review_version"] > rechecked["review_version"]
    assert code(review_act(ctx.client, edited, "recheck")) == "not_ready"

    again = confirm(ctx.client, invoice["id"])
    assert again["status"] == "in_review" and again["flags"][0]["judgement"] is None
    with SessionLocal() as db:
        set_context(db, org_id=ctx.org.id)
        assert {f.run for f in db.scalars(select(FreightFlag))} == {1, 2, 3}


def test_superseded_price_cannot_be_checked(ctx, monkeypatch):
    shipment = priced_shipment(ctx)
    invoice = confirmed_sample(ctx, monkeypatch, "a.pdf", amount="900.00")
    assert kinds(invoice) == {"freight_above"}
    version = ctx.get(shipment)["version"]
    moved = ctx.client.patch(
        f"{API}/shipments/{shipment['id']}",
        json={"version": version, "destination_country": "BR"},
    )
    assert moved.status_code == 200, moved.text
    rechecked = review_act(ctx.client, invoice, "recheck").json()
    assert kinds(rechecked) == {"cant_check"}
    assert rechecked["sections"][0]["expected"] is None


def test_already_billed_across_invoices(ctx, monkeypatch):
    priced_shipment(ctx)
    first = confirmed_sample(ctx, monkeypatch, "a.pdf")
    second = confirmed_sample(ctx, monkeypatch, "b.pdf", number="NTC-7")
    assert first["flags"] == [] and kinds(second) == {"already_billed"}
    same = confirmed_sample(ctx, monkeypatch, "c.pdf", number="ntc 2001", tax="0.00")
    assert kinds(same) == {"duplicate_invoice", "already_billed"}
    assert ctx.client.get(f"{URL}/{UUID(int=0)}").status_code == 404


def test_two_invoices_of_one_carrier_confirmed_at_once(ctx, monkeypatch):
    priced_shipment(ctx)
    waiting = []
    for number in ("P-1", "P-2"):
        use_sample(monkeypatch, f"{number}.pdf", data(number))
        waiting.append(fetched(ctx.client, freight_uploaded(ctx, f"{number}.pdf")))
    both_saved = threading.Barrier(2, timeout=10)
    checks = invoices.run_checks

    def together(context, invoice):
        both_saved.wait()  # each has inserted its invoice, which points at the carrier
        checks(context, invoice)

    monkeypatch.setattr(invoices, "run_checks", together)
    results = []

    def go(invoice):
        try:
            results.append(act(ctx.client, invoice, "confirm").status_code)
        except Exception as failure:
            results.append(type(failure).__name__)

    threads = [threading.Thread(target=go, args=(i,)) for i in waiting]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert results == [200, 200]


def carrier_named(ctx, name: str, code_: str) -> str:
    body = {"name": name, "code": code_, "modes": ["road"]}
    return ctx.client.post(f"{API}/carriers", json=body).json()["id"]


def test_a_chosen_carrier_survives_a_correction(ctx, monkeypatch):
    priced_shipment(ctx)
    chosen, second = carrier_named(ctx, "Other Freight", "OTF"), carrier_named(ctx, "Second", "SEC")
    use_sample(monkeypatch, "k.pdf", data("K-1"))
    invoice = confirm(ctx.client, freight_uploaded(ctx, "k.pdf"), carrier_id=chosen)

    def correct(invoice, **changes):
        values = {**invoice["data"], **changes}
        response = act(ctx.client, invoice, "edit", data=values, checked=[])
        assert response.status_code == 200, response.text
        return confirm(ctx.client, invoice["id"])

    invoice = correct(invoice, invoice_number="K-2")
    assert invoice["carrier"]["id"] == chosen
    # a corrected name is read again
    invoice = correct(invoice, carrier_name="Second")
    assert invoice["carrier"]["id"] == second


def test_billed_weight_without_a_unit_is_missing(ctx, monkeypatch):
    priced_shipment(ctx)
    values = data()
    values["shipments"][0]["weight_unit"] = None
    use_sample(monkeypatch, "w.pdf", values)
    invoice = fetched(ctx.client, freight_uploaded(ctx, "w.pdf"))
    assert invoice["missing"] == ["shipments.s1.weight_unit"]
    assert code(act(ctx.client, invoice, "confirm")) == "incomplete"


def test_an_invoice_sent_again_after_a_dispute_is_a_duplicate(ctx, monkeypatch):
    priced_shipment(ctx)
    confirmed_sample(ctx, monkeypatch, "a.pdf")
    with SessionLocal() as db:
        set_context(db, org_id=ctx.org.id)
        db.scalar(select(FreightInvoice)).status = "disputed"
        db.commit()
    again = confirmed_sample(ctx, monkeypatch, "b.pdf", tax="0.00")
    assert kinds(again) == {"duplicate_invoice"}  # not billed twice: the first is disputed
