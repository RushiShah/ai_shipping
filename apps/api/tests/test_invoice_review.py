import pytest
from sqlalchemy import select

from app.audit.models import AuditLog
from app.db import SessionLocal, set_context
from app.documents import samples
from tests import factories
from tests.helpers import API, code, login
from tests.invoice_helpers import (
    URL,
    act,
    confirm,
    fetched,
    freight_uploaded,
    priced_shipment,
    review_act,
    use_sample,
)

ADMIN, FINANCE = "admin@example.com", "finance@example.com"


def data(number="NTC-2001", amount="600.00") -> dict:
    """600 billed against 500 agreed: one flag."""
    return samples.freight_invoice(
        number,
        [samples.billed_shipment("s1", "NTC000000001", "100")],
        [samples.charge("c1", "s1", "Freight", amount)],
        tax="0",
        total=amount,
    )


def be(ctx, email: str) -> None:
    ctx.client.cookies.clear()
    login(ctx.client, email)


@pytest.fixture
def case(ctx, monkeypatch):
    """A shipment, and an invoice the admin uploaded and finance is now working on."""
    factories.make_user(ctx.org, "finance", email=FINANCE)
    shipment = priced_shipment(ctx)
    use_sample(monkeypatch, "a.pdf", data())
    invoice_id = freight_uploaded(ctx, "a.pdf")
    be(ctx, FINANCE)
    return shipment, invoice_id


def ok(response) -> dict:
    assert response.status_code == 200, response.text
    return response.json()


def judge(ctx, invoice, judgement="valid", note=None) -> dict:
    for flag in invoice["flags"]:
        url = f"flags/{flag['id']}"
        invoice = ok(review_act(ctx.client, invoice, url, judgement=judgement, note=note))
    return invoice


def recommend(ctx, invoice, action="dispute", note=None):
    return review_act(ctx.client, invoice, "recommend", action=action, note=note)


def recommended(ctx, case, action="dispute", judgement="valid", note="Overcharged") -> dict:
    invoice = judge(ctx, confirm(ctx.client, case[1]), judgement)
    return ok(recommend(ctx, invoice, action, note))


def test_recommend_needs_every_flag_judged(ctx, case):
    invoice = confirm(ctx.client, case[1])
    refused = recommend(ctx, invoice, "approve", "fine")
    assert refused.status_code == 409 and code(refused) == "unjudged"


def test_recommend_rules(ctx, case):
    invoice = judge(ctx, confirm(ctx.client, case[1]), "needs_info")
    assert code(recommend(ctx, invoice, "approve", "ok")) == "needs_information"
    invoice = judge(ctx, invoice, "valid")
    assert code(recommend(ctx, invoice, "approve")) == "note_required"
    invoice = judge(ctx, invoice, "invalid")
    assert code(recommend(ctx, invoice, "dispute")) == "note_required"
    done = ok(recommend(ctx, invoice, "dispute", "Ask for the rate sheet"))
    assert done["status"] == "recommended" and done["recommendation"] == "dispute"
    assert done["recommended_by"] == "finance"
    assert code(recommend(ctx, done, "dispute", "again")) == "not_ready"


def test_approve_without_flags_needs_no_note(ctx, monkeypatch, case):
    use_sample(monkeypatch, "b.pdf", data("NTC-2", "500.00"))
    be(ctx, ADMIN)
    invoice_id = freight_uploaded(ctx, "b.pdf")
    be(ctx, FINANCE)
    invoice = confirm(ctx.client, invoice_id)
    assert invoice["flags"] == []
    assert ok(recommend(ctx, invoice, "approve"))["status"] == "recommended"


@pytest.mark.parametrize("step", ["corrected", "confirmed", "matched", "judged", "recommended"])
def test_approver_must_be_someone_else(ctx, case, step):
    shipment, invoice_id = case

    def turn(name):
        be(ctx, ADMIN if name == step else FINANCE)

    turn("corrected")
    if step == "corrected":
        invoice = fetched(ctx.client, invoice_id)
        changed = {**invoice["data"], "invoice_number": "NTC-77"}
        ok(act(ctx.client, invoice, "edit", data=changed, checked=[]))
    turn("confirmed")
    invoice = confirm(ctx.client, invoice_id)
    turn("matched")
    if step == "matched":
        invoice = ok(
            review_act(ctx.client, invoice, "sections/s1/match", shipment_id=shipment["id"])
        )
    turn("judged")
    invoice = judge(ctx, invoice)
    turn("recommended")
    invoice = ok(recommend(ctx, invoice))
    be(ctx, ADMIN)
    assert fetched(ctx.client, invoice_id)["can_decide"] is False
    refused = review_act(ctx.client, invoice, "decide")
    assert refused.status_code == 403 and code(refused) == "same_person"


@pytest.mark.parametrize(("action", "status"), [("approve", "approved"), ("dispute", "disputed")])
def test_decide_confirms_recommendation(ctx, case, action, status):
    invoice = recommended(ctx, case, action)
    assert code(review_act(ctx.client, invoice, "decide")) == "forbidden"
    be(ctx, ADMIN)  # who only uploaded it
    assert fetched(ctx.client, case[1])["can_decide"] is True
    done = ok(review_act(ctx.client, invoice, "decide"))
    assert done["status"] == status and done["decided_by"] == "org_admin"
    assert done["can_decide"] is False
    if status == "disputed":
        assert "NTC-2001" in done["dispute_summary"]
        assert "USD 600.00" in done["dispute_summary"] and "Overcharged" in done["dispute_summary"]
    else:
        assert done["dispute_summary"] is None


def test_return_goes_back_with_note(ctx, case):
    invoice = recommended(ctx, case)
    be(ctx, ADMIN)
    assert review_act(ctx.client, invoice, "return", note=" ").status_code == 422
    back = ok(review_act(ctx.client, invoice, "return", note="Check the weight"))
    assert (back["status"], back["returned_note"]) == ("in_review", "Check the weight")
    assert back["recommendation"] is None
    be(ctx, FINANCE)
    judged = judge(ctx, back)
    assert judged["returned_note"] == "Check the weight"
    assert ok(recommend(ctx, judged, "dispute"))["returned_note"] is None


def test_judging_a_recommended_invoice_reopens_it(ctx, case):
    invoice = recommended(ctx, case)
    again = judge(ctx, invoice, "invalid")
    assert again["status"] == "in_review" and again["recommendation"] is None


def test_frozen_after_decision(ctx, case):
    invoice = recommended(ctx, case)
    be(ctx, ADMIN)
    done = ok(review_act(ctx.client, invoice, "decide"))
    flag = done["flags"][0]["id"]
    attempts = [
        act(ctx.client, done, "edit", data=done["data"], checked=[]),
        act(ctx.client, done, "confirm"),
        review_act(ctx.client, done, "sections/s1/match", shipment_id=None),
        review_act(ctx.client, done, "recheck"),
        review_act(ctx.client, done, f"flags/{flag}", judgement="invalid"),
        ctx.client.delete(f"{URL}/{done['id']}"),
    ]
    assert [(r.status_code, code(r)) for r in attempts] == [(409, "frozen")] * 6


def reprice(ctx, shipment, monkeypatch):
    version = ctx.get(shipment)["version"]
    packages = [{"count": 1, "weight": "150", "weight_unit": "kg"}]
    ok(
        ctx.client.patch(
            f"{API}/shipments/{shipment['id']}", json={"version": version, "packages": packages}
        )
    )


def delete(ctx, shipment, monkeypatch):
    assert ctx.client.delete(f"{API}/shipments/{shipment['id']}").status_code == 204


def bill_again(ctx, shipment, monkeypatch):
    use_sample(monkeypatch, "again.pdf", data("NTC-9", "500.00"))
    confirm(ctx.client, freight_uploaded(ctx, "again.pdf"))


@pytest.mark.parametrize("change", [reprice, delete, bill_again])
def test_stale_checks_block_approval(ctx, monkeypatch, case, change):
    invoice = recommended(ctx, case, "approve")
    be(ctx, ADMIN)
    change(ctx, case[0], monkeypatch)
    refused = review_act(ctx.client, invoice, "decide")
    assert refused.status_code == 409 and code(refused) == "checks_changed"
    assert ok(review_act(ctx.client, invoice, "recheck"))["status"] == "in_review"


def test_wrong_review_version_409(ctx, case):
    invoice = confirm(ctx.client, case[1])
    judge(ctx, invoice)
    stale = review_act(ctx.client, invoice, "recommend", action="dispute", note="x")
    assert stale.status_code == 409 and code(stale) == "version_conflict"


def test_unconfirmed_after_correction_blocks_review(ctx, case):
    invoice = recommended(ctx, case)
    changed = {**invoice["data"], "invoice_number": "NTC-5"}
    edited = ok(act(ctx.client, invoice, "edit", data=changed, checked=[]))
    assert edited["status"] == "needs_review" and edited["can_decide"] is False
    be(ctx, ADMIN)
    assert code(review_act(ctx.client, edited, "decide")) == "not_ready"


def test_each_step_is_audited(ctx, case):
    invoice = recommended(ctx, case, "approve")
    be(ctx, ADMIN)
    ok(review_act(ctx.client, invoice, "decide"))
    with SessionLocal() as db:
        set_context(db, org_id=ctx.org.id)
        rows = db.scalars(select(AuditLog).where(AuditLog.entity_type == "freight_invoice"))
        assert {r.action for r in rows} == {"confirmed", "judged", "recommended", "approved"}


def test_history_says_who_did_what(ctx, case):
    invoice = recommended(ctx, case, note="Overcharged by 100")
    be(ctx, "admin@example.com")
    done = ok(review_act(ctx.client, invoice, "decide"))
    actions = done["actions"]
    assert [a["action"] for a in actions][-2:] == ["recommended", "disputed"]
    assert actions[0]["action"] == "confirmed" and actions[-2]["note"] == "Overcharged by 100"
    assert all(a["by"] and a["at"] for a in actions)
