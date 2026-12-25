from app.documents import samples
from tests import factories
from tests.document_helpers import (
    PDF,
    read_all,
    read_sample,
    sign_in_as,
    stored_files,
    uploaded,
)
from tests.helpers import API, code, login
from tests.invoice_helpers import CLEAN, URL, act, fetched, freight_uploaded, send, sent


def test_upload_is_read_as_freight_invoice(ctx):
    invoice = fetched(ctx.client, freight_uploaded(ctx))
    assert invoice["status"] == "needs_review" and invoice["simulated"] is True
    assert invoice["data"]["total"] == "649.00"
    assert [c["name"] for c in invoice["data"]["charges"]] == ["Freight", "Fuel surcharge"]
    assert invoice["missing"] == [] and invoice["review_version"] is None
    file = ctx.client.get(f"{URL}/{invoice['id']}/file")
    assert file.content == samples.build(CLEAN)


def test_freight_files_are_invisible_to_documents(ctx):
    freight = freight_uploaded(ctx)
    trade = read_sample(ctx, "matching-invoice.pdf")
    listed = ctx.client.get(f"{API}/documents").json()["items"]
    assert [d["id"] for d in listed] == [trade["id"]]
    document = f"{API}/documents/{freight}"
    assert ctx.client.get(document).status_code == 404
    assert ctx.client.get(f"{document}/file").status_code == 404
    body = {"version": 2, "data": {}, "checked": []}
    assert ctx.client.patch(document, json=body).status_code == 404
    assert ctx.client.delete(document).status_code == 404
    assert ctx.client.get(f"{URL}/{trade['id']}").status_code == 404


def test_wrong_family_fails_with_directions(ctx):
    here = sent(ctx.client, samples.build("matching-invoice.pdf"), "matching-invoice.pdf")
    there = uploaded(ctx, samples.build(CLEAN), CLEAN)["document"]["id"]
    read_all()
    invoice = fetched(ctx.client, here)
    assert invoice["status"] == "failed" and "not a freight invoice" in invoice["error"]
    assert invoice["data"] is None
    document = ctx.client.get(f"{API}/documents/{there}").json()
    assert document["status"] == "failed"
    assert "Upload it under Freight invoices" in document["error"]
    assert document["doc_type"] is None


def test_same_file_twice_is_reported(ctx):
    assert send(ctx.client, samples.build(CLEAN)).json()["duplicate"] is False
    assert send(ctx.client, samples.build(CLEAN)).json()["duplicate"] is True


def test_failed_file_entered_by_hand_and_edit_and_retry(ctx):
    invoice_id = sent(ctx.client, PDF)
    read_all()
    invoice = fetched(ctx.client, invoice_id)
    assert invoice["status"] == "failed"

    retried = act(ctx.client, invoice, "retry").json()
    assert retried["status"] == "queued"
    read_all()
    invoice = fetched(ctx.client, invoice_id)

    by_hand = act(ctx.client, invoice, "manual").json()
    assert by_hand["status"] == "needs_review" and "charges" in by_hand["missing"]
    data = {**by_hand["data"], "invoice_number": "H-1"}
    saved = act(ctx.client, by_hand, "edit", data=data, checked=[]).json()
    assert saved["data"]["invoice_number"] == "H-1"
    assert [c["path"] for c in saved["changes"]] == ["invoice_number"]
    assert code(act(ctx.client, by_hand, "edit", data=data, checked=[])) == "version_conflict"


def test_access(client, ctx):
    invoice_id = freight_uploaded(ctx)
    sign_in_as(client, ctx, "viewer")
    assert client.get(f"{URL}/{invoice_id}").status_code == 403
    sign_in_as(client, ctx, "ops_manager")
    assert client.get(f"{URL}/{invoice_id}").status_code == 200
    assert send(client, PDF).status_code == 403
    sign_in_as(client, ctx, "finance", project_ids=[ctx.project])
    assert client.get(f"{URL}/{invoice_id}").status_code == 403

    other = factories.make_org("Org B")
    factories.make_user(other, "org_admin", email="b@example.com")
    client.cookies.clear()
    login(client, "b@example.com")
    assert client.get(f"{URL}/{invoice_id}").status_code == 404


def test_delete_removes_stored_file(ctx):
    before = len(stored_files())
    invoice_id = freight_uploaded(ctx)
    assert len(stored_files()) == before + 1
    assert ctx.client.delete(f"{URL}/{invoice_id}").status_code == 204
    assert ctx.client.get(f"{URL}/{invoice_id}").status_code == 404
    assert len(stored_files()) == before
