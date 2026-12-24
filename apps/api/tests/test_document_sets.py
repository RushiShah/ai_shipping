from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import select

from app.audit.models import AuditLog
from app.db import SessionLocal, set_context
from tests import factories
from tests.document_helpers import confirmed, edited, read_sample, sign_in_as
from tests.helpers import API, code, login


def pair(ctx, prefix="matching", confirm=True):
    invoice = read_sample(ctx, f"{prefix}-invoice.pdf")
    packing = read_sample(ctx, f"{prefix}-packing-list.pdf", set_id=invoice["set_id"])
    if confirm:
        confirmed(ctx.client, invoice)
        confirmed(ctx.client, packing)
    return invoice["set_id"], invoice, packing


def get_set(ctx, set_id):
    return ctx.client.get(f"{API}/document-sets/{set_id}").json()


def draft(ctx, set_id):
    response = ctx.client.get(f"{API}/document-sets/{set_id}/shipment-draft")
    assert response.status_code == 200, response.text
    return response.json()


def versions(ctx, set_id) -> dict:
    response = ctx.client.get(f"{API}/document-sets/{set_id}/shipment-draft")
    return response.json()["versions"] if response.status_code == 200 else {}


def create(ctx, set_id, acknowledged=False, reference="DOC-1", seen=None, **extra):
    body = ctx.body(reference=reference, **extra)
    return ctx.client.post(
        f"{API}/document-sets/{set_id}/shipment",
        json={
            "shipment": body,
            "acknowledged_differences": acknowledged,
            "versions": versions(ctx, set_id) if seen is None else seen,
        },
    )


def link(ctx, set_id, shipment):
    return ctx.client.put(
        f"{API}/document-sets/{set_id}/shipment-link", json={"shipment_id": shipment["id"]}
    )


def test_the_draft_is_filled_from_both_documents(ctx):
    set_id, _, _ = pair(ctx)
    values = draft(ctx, set_id)
    assert values["project_id"] == ctx.project
    assert (values["origin_city"], values["origin_country"]) == ("Pune", "IN")
    assert (values["destination_city"], values["destination_country"]) == ("Dubai", "AE")
    assert (values["declared_value"], values["declared_currency"]) == ("5400.00", "USD")
    assert {p["role"]: p["name"] for p in values["parties"]} == {
        "shipper": "Western Pumps Pvt Ltd",
        "consignee": "Gulf Industrial Supplies LLC",
    }
    assert {a["kind"]: a["line1"] for a in values["addresses"]} == {
        "pickup": "12 MIDC Road",
        "delivery": "Warehouse 7, Al Quoz",
    }
    assert [(i["description"], i["quantity"], i["currency"]) for i in values["items"]] == [
        ("Centrifugal pump", 4, "USD"),
        ("Seal kit", 20, "USD"),
    ]
    assert [(p["count"], p["weight"]) for p in values["packages"]] == [(4, "55"), (1, "20")]


def test_the_set_shows_its_documents_and_no_differences(ctx):
    set_id, _, _ = pair(ctx, confirm=False)
    body = get_set(ctx, set_id)
    assert len(body["documents"]) == 2 and body["differences"] == []
    assert body["missing_types"] == [] and body["shipment"] is None
    assert body["blocked"] == "Confirm every document first"


def test_creating_links_the_set_and_marks_the_shipment_source(ctx):
    set_id, invoice, packing = pair(ctx)
    values = draft(ctx, set_id)
    for extra in ("project_id", "differences", "versions"):
        values.pop(extra)
    response = create(ctx, set_id, **{k: v for k, v in values.items() if v is not None})
    assert response.status_code == 201, response.text
    shipment = response.json()
    assert shipment["data_origin"] == "document"
    assert len(shipment["items"]) == 2
    body = get_set(ctx, set_id)
    assert body["shipment"] == {"id": shipment["id"], "reference": "DOC-1"}
    assert body["link_kind"] == "created" and body["differences"] == []
    with SessionLocal() as db:
        set_context(db, org_id=ctx.org.id)
        [entry] = db.scalars(select(AuditLog).where(AuditLog.action == "create_shipment")).all()
    assert sorted(entry.after["documents"]) == sorted([invoice["id"], packing["id"]])


def test_creating_twice_makes_one_shipment(ctx):
    set_id, _, _ = pair(ctx)
    assert create(ctx, set_id).status_code == 201
    second = create(ctx, set_id, reference="DOC-2")
    assert (second.status_code, code(second)) == (409, "already_linked")
    assert ctx.client.get(f"{API}/shipments").json()["total"] == 1


def test_two_simultaneous_creates_make_one_shipment(ctx):
    set_id, _, _ = pair(ctx)
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda n: create(ctx, set_id, reference=f"R-{n}"), [1, 2]))
    assert sorted(r.status_code for r in results) == [201, 409]
    assert ctx.client.get(f"{API}/shipments").json()["total"] == 1


def test_open_differences_must_be_acknowledged_and_are_audited(ctx):
    set_id, _, _ = pair(ctx, "differences")
    found = {d["check"] for d in get_set(ctx, set_id)["differences"]}
    assert {"total_quantity", "quantity", "gross_weight"} <= found
    refused = create(ctx, set_id)
    assert (refused.status_code, code(refused)) == (409, "differences_not_acknowledged")
    assert create(ctx, set_id, acknowledged=True).status_code == 201
    with SessionLocal() as db:
        set_context(db, org_id=ctx.org.id)
        [entry] = db.scalars(select(AuditLog).where(AuditLog.action == "create_shipment")).all()
    assert any("Gross weight" in line for line in entry.after["differences"])


def test_unconfirmed_or_duplicate_type_sets_cannot_create(ctx):
    set_id, _, _ = pair(ctx, confirm=False)
    assert code(create(ctx, set_id)) == "not_confirmed"
    assert ctx.client.get(f"{API}/document-sets/{set_id}/shipment-draft").status_code == 409
    other = read_sample(ctx, "matching-invoice.pdf")
    confirmed(ctx.client, other)
    second = read_sample(ctx, "differences-invoice.pdf", set_id=other["set_id"])
    confirmed(ctx.client, second)
    assert code(create(ctx, other["set_id"])) == "duplicate_type"
    assert get_set(ctx, other["set_id"])["differences"] == []


def test_one_document_is_enough_and_the_missing_type_is_named(ctx):
    invoice = read_sample(ctx, "matching-invoice.pdf")
    confirmed(ctx.client, invoice)
    body = get_set(ctx, invoice["set_id"])
    assert body["missing_types"] == ["packing_list"] and body["blocked"] is None
    assert draft(ctx, invoice["set_id"])["packages"] == []
    assert create(ctx, invoice["set_id"]).status_code == 201


def test_attaching_never_changes_the_shipment_and_shows_differences(ctx):
    set_id, _, _ = pair(ctx, confirm=False)
    shipment = ctx.create(
        parties=[{"role": "consignee", "name": "Somebody Else"}],
        packages=[{"count": 1, "weight": "10", "weight_unit": "kg"}],
    )
    response = link(ctx, set_id, shipment)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["link_kind"] == "attached"
    found = {(d["check"], d["right_label"]) for d in body["differences"]}
    assert ("consignee", "Shipment") in found and ("gross_weight", "Shipment") in found
    assert ctx.get(shipment)["version"] == shipment["version"]
    [listed] = ctx.client.get(f"{API}/shipments/{shipment['id']}/documents").json()
    assert listed["id"] == set_id
    assert code(link(ctx, set_id, shipment)) == "already_linked"


def test_an_attached_link_can_be_removed_a_created_one_cannot(ctx):
    set_id, _, _ = pair(ctx)
    shipment = ctx.create()
    url = f"{API}/document-sets/{set_id}/shipment-link"
    link(ctx, set_id, shipment)
    assert ctx.client.delete(url).json()["shipment"] is None
    assert create(ctx, set_id).status_code == 201
    assert code(ctx.client.delete(url)) == "link_is_permanent"


def test_a_deleted_shipment_frees_the_set(ctx):
    set_id, _, _ = pair(ctx)
    first = create(ctx, set_id).json()
    assert ctx.client.delete(f"{API}/shipments/{first['id']}").status_code == 204
    body = get_set(ctx, set_id)
    assert body["shipment"] is None and body["blocked"] is None
    assert create(ctx, set_id, reference="DOC-2").status_code == 201


def test_a_set_and_its_shipment_must_share_a_project(ctx):
    set_id, _, _ = pair(ctx)
    other = str(factories.add_project(ctx.org, "Other"))
    assert code(create(ctx, set_id, project_id=other)) == "project_mismatch"
    shipment = ctx.create(project_id=other)
    assert code(link(ctx, set_id, shipment)) == "project_mismatch"


def test_shipment_actions_need_permission_and_stay_in_scope(ctx, client):
    set_id, _, _ = pair(ctx)
    shipment = ctx.create()
    sign_in_as(client, ctx, "compliance")  # may review, may not create shipments
    assert create(ctx, set_id).status_code == 403
    sign_in_as(client, ctx, "viewer")
    assert link(ctx, set_id, shipment).status_code == 403
    assert client.delete(f"{API}/document-sets/{set_id}/shipment-link").status_code == 403
    elsewhere = factories.add_project(ctx.org, "Elsewhere")
    sign_in_as(client, ctx, "operator", project_ids=[elsewhere])
    assert client.get(f"{API}/document-sets/{set_id}").status_code == 404
    assert client.get(f"{API}/document-sets/{set_id}/shipment-draft").status_code == 404
    assert create(ctx, set_id).status_code == 404
    assert client.get(f"{API}/shipments/{shipment['id']}/documents").status_code == 404


def test_a_document_changed_since_the_form_was_opened_stops_creation(ctx):
    set_id, invoice, _ = pair(ctx, "differences")
    seen = versions(ctx, set_id)
    opened = draft(ctx, set_id)
    assert opened["differences"] and set(opened["versions"]) >= {invoice["id"]}
    current = ctx.client.get(f"{API}/documents/{invoice['id']}").json()
    changed = edited(ctx.client, current, buyer_name="Someone Unseen").json()
    confirmed(ctx.client, changed)
    response = create(ctx, set_id, acknowledged=True, seen=seen)
    assert (response.status_code, code(response)) == (409, "version_conflict")
    assert ctx.client.get(f"{API}/shipments").json()["total"] == 0


def test_shipment_details_are_hidden_without_shipment_access(ctx, client):
    set_id, _, _ = pair(ctx, confirm=False)
    shipment = ctx.create(parties=[{"role": "consignee", "name": "Hidden Buyer"}])
    link(ctx, set_id, shipment)
    factories.make_custom_role_user(ctx.org, "papers@example.com", {"documents:view"})
    client.cookies.clear()
    login(client, "papers@example.com")
    body = get_set(ctx, set_id)
    assert body["shipment"] is None and body["link_kind"] is None
    assert "Hidden Buyer" not in str(body) and shipment["id"] not in str(body)


def test_skipped_comparisons_are_said_so(ctx):
    set_id, _, _ = pair(ctx, confirm=False)
    assert get_set(ctx, set_id)["notes"] == []
    read_sample(ctx, "differences-invoice.pdf", set_id=set_id)
    [note] = get_set(ctx, set_id)["notes"]
    assert "more than one invoice" in note
