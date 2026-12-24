from sqlalchemy import select

from app.audit.models import AuditLog
from app.db import SessionLocal, set_context
from app.documents import fields
from app.documents.models import Document, DocumentExtraction, DocumentSet
from tests import factories
from tests.document_helpers import (
    PDF,
    act,
    confirmed,
    edited,
    read_all,
    read_sample,
    sign_in_as,
    uploaded,
)
from tests.helpers import API, code


def rows(ctx, model):
    with SessionLocal() as db:
        set_context(db, org_id=ctx.org.id)
        return db.scalars(select(model)).all()


def get(ctx, document):
    return ctx.client.get(f"{API}/documents/{document['id']}").json()


def test_a_read_document_shows_data_confidence_and_what_needs_attention(ctx):
    document = read_sample(ctx, "low-confidence-invoice.pdf")
    assert document["simulated"] is True
    assert document["unchecked"] == ["buyer_name", "total_value"]
    assert document["missing"] == []
    assert document["pages"]["total_value"] == 1
    missing = read_sample(ctx, "missing-field-invoice.pdf")
    assert missing["missing"] == ["invoice_date", "currency"]


def test_correcting_records_old_and_new_and_keeps_the_extraction(ctx):
    document = read_sample(ctx, "matching-invoice.pdf")
    items = [{**document["data"]["items"][0], "quantity": 5}]
    items.append({"id": "new1", "description": "Gasket", "quantity": 2})
    response = edited(ctx.client, document, buyer_name="Gulf Supplies", items=items)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["version"] == document["version"] + 1
    changes = {c["path"]: (c["old"], c["new"]) for c in body["changes"]}
    assert changes["buyer_name"] == ("Gulf Industrial Supplies LLC", "Gulf Supplies")
    assert changes["items.r1.quantity"] == ("4", "5")
    assert changes["items.new1.description"] == (None, "Gasket")
    assert changes["items.r2"] == ("row removed", None)
    assert body["changes"][0]["by"] == "org_admin"
    [extraction] = rows(ctx, DocumentExtraction)
    assert extraction.data["buyer_name"] == "Gulf Industrial Supplies LLC"


def test_saving_without_changes_changes_nothing(ctx):
    document = read_sample(ctx, "matching-invoice.pdf")
    body = edited(ctx.client, document).json()
    assert (body["version"], body["changes"]) == (document["version"], [])


def test_confirm_is_blocked_by_missing_or_unchecked_fields(ctx):
    missing = read_sample(ctx, "missing-field-invoice.pdf")
    response = act(ctx.client, missing, "confirm")
    assert (response.status_code, code(response)) == (409, "incomplete")
    low = read_sample(ctx, "low-confidence-invoice.pdf")
    assert code(act(ctx.client, low, "confirm")) == "incomplete"
    ticked = edited(ctx.client, low, checked=["total_value"], buyer_name="Corrected").json()
    assert ticked["unchecked"] == []
    assert confirmed(ctx.client, ticked)["status"] == "confirmed"


def test_confirm_then_edit_returns_to_needs_review(ctx):
    document = confirmed(ctx.client, read_sample(ctx, "matching-invoice.pdf"))
    assert code(act(ctx.client, document, "confirm")) == "not_ready"
    body = edited(ctx.client, document, invoice_number="INV-9").json()
    assert body["status"] == "needs_review"


def test_a_stale_version_is_refused(ctx):
    document = read_sample(ctx, "matching-invoice.pdf")
    assert edited(ctx.client, document, invoice_number="A").status_code == 200
    for response in (
        edited(ctx.client, document, invoice_number="B"),
        act(ctx.client, document, "confirm"),
    ):
        assert (response.status_code, code(response)) == (409, "version_conflict")


def test_invalid_values_are_refused(ctx):
    document = read_sample(ctx, "matching-invoice.pdf")
    assert edited(ctx.client, document, currency="rupees").status_code == 422
    assert edited(ctx.client, document, surprise="x").status_code == 422
    twice = [document["data"]["items"][0]] * 2
    assert edited(ctx.client, document, items=twice).status_code == 422


def test_changing_type_keeps_fields_with_the_same_name(ctx):
    document = read_sample(ctx, "matching-invoice.pdf")
    body = act(ctx.client, document, "type", doc_type="packing_list").json()
    assert body["doc_type"] == "packing_list" and body["status"] == "needs_review"
    assert body["data"]["gross_weight"] == "240"
    assert body["data"]["items"][0]["quantity"] == 4
    assert "invoice_number" not in body["data"]


def test_a_failed_document_can_be_entered_by_hand(ctx):
    uploaded(ctx, PDF)
    read_all()
    [summary] = ctx.client.get(f"{API}/documents").json()["items"]
    document = get(ctx, summary)
    assert document["data"] is None and document["missing"] == []
    body = act(ctx.client, document, "type", doc_type="commercial_invoice").json()
    assert body["status"] == "needs_review" and body["error"] is None
    assert "invoice_number" in body["missing"]


def test_a_failed_document_can_be_retried(ctx):
    document = read_sample(ctx, "always-fails.pdf")
    assert document["status"] == "queued"
    with SessionLocal() as db:
        set_context(db, org_id=ctx.org.id)
        from app.documents.models import Document, DocumentJob

        db.get_one(Document, document["id"]).status = "failed"
        db.query(DocumentJob).delete()
        db.commit()
    failed = get(ctx, document)
    body = act(ctx.client, failed, "retry").json()
    assert (body["status"], body["error"]) == ("queued", None)
    with SessionLocal() as db:
        set_context(db, org_id=ctx.org.id)
        assert db.scalar(select(DocumentJob.attempts)) == 0
    assert code(act(ctx.client, body, "retry")) == "not_ready"


def test_editing_is_refused_while_queued(ctx):
    queued = get(ctx, uploaded(ctx)["document"])
    for response in (
        act(ctx.client, queued, "edit", data={}, checked=[]),
        act(ctx.client, queued, "confirm"),
        act(ctx.client, queued, "type", doc_type="packing_list"),
    ):
        assert (response.status_code, code(response)) == (409, "not_ready")


def test_move_needs_both_sets_unlinked_and_the_same_project(ctx):
    first = read_sample(ctx, "matching-invoice.pdf")
    second = read_sample(ctx, "matching-packing-list.pdf")
    moved = act(ctx.client, second, "move", set_id=first["set_id"]).json()
    assert moved["set_id"] == first["set_id"]
    assert len(rows(ctx, DocumentSet)) == 1  # the emptied set is gone
    apart = act(ctx.client, moved, "move", set_id=None).json()
    assert apart["set_id"] != first["set_id"]

    other_project = factories.add_project(ctx.org, "Other")
    third = read_sample(ctx, "differences-invoice.pdf", project_id=other_project)
    response = act(ctx.client, apart, "move", set_id=third["set_id"])
    assert code(response) == "project_mismatch"

    shipment = ctx.create()
    with SessionLocal() as db:
        set_context(db, org_id=ctx.org.id)
        target = db.get_one(DocumentSet, first["set_id"])
        target.shipment_id, target.link_kind = shipment["id"], "attached"
        db.commit()
    assert code(act(ctx.client, apart, "move", set_id=first["set_id"])) == "set_linked"


def test_every_change_is_audited(ctx):
    document = read_sample(ctx, "matching-invoice.pdf")
    document = edited(ctx.client, document, invoice_number="X").json()
    document = confirmed(ctx.client, document)
    document = act(ctx.client, document, "type", doc_type="packing_list").json()
    act(ctx.client, document, "move", set_id=None)
    actions = {a.action for a in rows(ctx, AuditLog) if a.entity_type == "document"}
    assert {"upload", "correct", "confirm", "change_type", "move"} <= actions


def test_review_needs_permission_and_scope(ctx, client):
    document = read_sample(ctx, "matching-invoice.pdf")
    sign_in_as(client, ctx, "viewer")
    for action, body in (
        ("edit", {"data": document["data"], "checked": []}),
        ("confirm", {}),
        ("type", {"doc_type": "packing_list"}),
        ("retry", {}),
        ("move", {"set_id": None}),
    ):
        assert act(client, document, action, **body).status_code == 403, action
    elsewhere = factories.add_project(ctx.org, "Elsewhere")
    sign_in_as(client, ctx, "operator", project_ids=[elsewhere])
    assert act(client, document, "confirm").status_code == 404


def test_changing_type_and_back_loses_nothing_and_leaves_a_record(ctx):
    document = read_sample(ctx, "matching-invoice.pdf")
    document = edited(ctx.client, document, buyer_name="Corrected Buyer").json()
    as_list = act(ctx.client, document, "type", doc_type="packing_list").json()
    changes = {(c["path"], c["old"], c["new"]) for c in as_list["changes"]}
    assert ("doc_type", "commercial_invoice", "packing_list") in changes
    assert ("invoice_number", "INV-2026-001", None) in changes
    assert ("items.r1.unit_price", "1200.00", None) in changes
    as_list = edited(
        ctx.client, as_list, items=[{**as_list["data"]["items"][0], "quantity": 9}]
    ).json()
    back = act(ctx.client, as_list, "type", doc_type="commercial_invoice").json()
    assert back["data"]["invoice_number"] == "INV-2026-001"
    assert back["data"]["buyer_name"] == "Corrected Buyer"
    [item] = back["data"]["items"]  # the row removed as a packing list stays removed
    assert (item["quantity"], item["unit_price"]) == (9, "1200.00")


def test_a_reading_comes_back_when_changing_to_its_type(ctx):
    document = read_sample(ctx, "matching-invoice.pdf")
    with SessionLocal() as db:
        set_context(db, org_id=ctx.org.id)
        stored = db.get_one(Document, document["id"])
        stored.doc_type, stored.data = "packing_list", fields.clean("packing_list", {})
        db.commit()
    back = act(ctx.client, get(ctx, document), "type", doc_type="commercial_invoice").json()
    assert back["data"]["invoice_number"] == "INV-2026-001"
