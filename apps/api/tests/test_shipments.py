from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.audit.models import AuditLog
from app.db import set_context
from tests import factories
from tests.helpers import API, code, login

TODAY = datetime.now(UTC).date()


def day(offset):
    return (TODAY + timedelta(days=offset)).isoformat()


def refs(client, **params):
    items = client.get(f"{API}/shipments", params={**params, "page_size": 100}).json()["items"]
    return sorted(i["reference"] for i in items)


def make_carrier(client, code="BLU"):
    body = {"name": f"Carrier {code}", "code": code, "modes": ["road"]}
    return client.post(f"{API}/carriers", json=body).json()["id"]


def test_create_returns_detail_with_children(ctx):
    created = ctx.create(
        parties=[{"role": "shipper", "name": "Acme"}, {"role": "consignee", "name": "Gulf Co"}],
        addresses=[{"kind": "delivery", "line1": "1 Sheikh Road"}],
        items=[{"description": "Valves", "quantity": 10}],
        packages=[{"count": 2, "weight": "12.5", "weight_unit": "kg"}],
        declared_value="1500.00",
        declared_currency="usd",
        estimated_delivery=day(5),
    )
    assert created["status"] == "draft" and created["data_origin"] == "manual"
    assert created["origin_country"] == "IN" and created["declared_currency"] == "USD"
    assert [p["role"] for p in created["parties"]] == ["consignee", "shipper"]
    assert created["packages"][0]["weight"] == "12.500"
    assert created["allowed_transitions"] == ["cancelled", "ready_for_dispatch"]
    assert [e["estimated_delivery"] for e in created["estimates"]] == [day(5)]
    assert [h["to_status"] for h in created["history"]] == ["draft"]


def test_value_without_currency_and_bad_country_are_422(ctx):
    for extra in ({"declared_value": "5"}, {"origin_country": "India"}, {"reference": " "}):
        r = ctx.client.post(f"{API}/shipments", json=ctx.body(**extra))
        assert r.status_code == 422, extra


def test_search_by_reference_tracking_and_carrier(ctx):
    carrier = make_carrier(ctx.client)
    ctx.create(reference="ABC-100", tracking_number="TRK9", carrier_id=carrier)
    ctx.create(reference="XYZ_200")
    assert refs(ctx.client, q="abc") == ["ABC-100"]
    assert refs(ctx.client, q="trk9") == ["ABC-100"]
    assert refs(ctx.client, q="_") == ["XYZ_200"]  # not a wildcard
    assert refs(ctx.client, carrier_id=carrier) == ["ABC-100"]
    assert refs(ctx.client, origin="pun", destination="AE") == ["ABC-100", "XYZ_200"]
    assert refs(ctx.client, status="booked") == []
    assert refs(ctx.client, created_from=day(1)) == []


def test_duplicate_reference_is_409_even_after_delete(ctx):
    first = ctx.create()
    r = ctx.client.post(f"{API}/shipments", json=ctx.body())
    assert r.status_code == 409 and code(r) == "duplicate_reference"
    assert ctx.client.delete(f"{API}/shipments/{first['id']}").status_code == 204
    assert ctx.client.post(f"{API}/shipments", json=ctx.body()).status_code == 409


def test_duplicate_tracking_warns_or_blocks_by_setting(ctx):
    carrier = make_carrier(ctx.client)
    ctx.create(carrier_id=carrier, tracking_number="T1")
    warned = ctx.create(reference="SHP-2", carrier_id=carrier, tracking_number="T1")
    assert "tracking number" in warned["warnings"][0]
    ctx.client.patch(f"{API}/organization", json={"duplicate_tracking": "block"})
    body = ctx.body(reference="SHP-3", carrier_id=carrier, tracking_number="T1")
    r = ctx.client.post(f"{API}/shipments", json=body)
    assert r.status_code == 409 and code(r) == "duplicate_tracking"


def test_update_checks_version(ctx):
    shipment = ctx.create()
    url = f"{API}/shipments/{shipment['id']}"
    ok = ctx.client.patch(url, json={"version": 1, "service_level": "express"})
    assert ok.status_code == 200 and ok.json()["version"] == 2
    stale = ctx.client.patch(url, json={"version": 1, "service_level": "economy"})
    assert stale.status_code == 409 and code(stale) == "version_conflict"
    assert ctx.get(shipment)["service_level"] == "express"


def test_update_can_clear_optional_but_not_required_fields(ctx):
    carrier = make_carrier(ctx.client)
    shipment = ctx.create(carrier_id=carrier, estimated_delivery=day(3))
    url = f"{API}/shipments/{shipment['id']}"
    r = ctx.client.patch(url, json={"version": 1, "carrier_id": None, "estimated_delivery": day(4)})
    assert r.json()["carrier_id"] is None and len(r.json()["estimates"]) == 2
    r = ctx.client.patch(url, json={"version": 2, "origin_city": None})
    assert r.status_code == 422


def test_invalid_transition_and_stale_status_change(ctx):
    shipment = ctx.create()
    url = f"{API}/shipments/{shipment['id']}/status"
    r = ctx.client.post(url, json={"to": "delivered", "version": 1})
    assert r.status_code == 409 and code(r) == "invalid_transition"
    ctx.move(shipment, "ready_for_dispatch")
    r = ctx.client.post(url, json={"to": "booked", "version": 1})
    assert code(r) == "version_conflict"


def test_status_changes_record_history_events_and_dates(ctx):
    shipment = ctx.create(estimated_delivery=day(9))
    final = ctx.move(
        shipment,
        "ready_for_dispatch",
        "booked",
        "pickup_scheduled",
        "picked_up",
        "in_transit",
        "out_for_delivery",
        "delivered",
    )
    assert final["actual_delivery"] == day(0)
    assert [h["to_status"] for h in final["history"]][-2:] == ["out_for_delivery", "delivered"]
    assert len(final["events"]) == 7 and {e["source"] for e in final["events"]} == {"manual"}
    assert all(e["applied"] for e in final["events"])
    assert final["allowed_transitions"] == []


def test_cancel_and_delete_need_their_own_permissions(ctx):
    shipment = ctx.create()
    factories.make_user(ctx.org, "operator", email="op@example.com")
    login(ctx.client, "op@example.com")
    r = ctx.client.post(
        f"{API}/shipments/{shipment['id']}/status", json={"to": "cancelled", "version": 1}
    )
    assert r.status_code == 403
    assert ctx.client.delete(f"{API}/shipments/{shipment['id']}").status_code == 403


def test_only_drafts_can_be_deleted(ctx):
    shipment = ctx.create()
    ctx.move(shipment, "ready_for_dispatch")
    r = ctx.client.delete(f"{API}/shipments/{shipment['id']}")
    assert r.status_code == 409 and code(r) == "not_a_draft"


def test_notes_and_costs(ctx):
    shipment = ctx.create()
    url = f"{API}/shipments/{shipment['id']}"
    assert ctx.client.post(f"{url}/notes", json={"body": "Call first"}).status_code == 201
    costs = [
        {"kind": "quoted", "amount": "100", "currency": "USD"},
        {"kind": "actual", "amount": "120.5", "currency": "USD"},
    ]
    body = {"version": shipment["version"], "costs": costs}
    assert ctx.client.put(f"{url}/costs", json=body).status_code == 200
    detail = ctx.get(shipment)
    assert detail["notes"][0]["author_name"] == "org_admin"
    assert [c["amount"] for c in detail["costs"]] == ["120.50", "100.00"]
    again = {"version": detail["version"], "costs": [costs[0], costs[0]]}
    assert ctx.client.put(f"{url}/costs", json=again).status_code == 422


def test_flags(ctx):
    ctx.create(reference="LATE", estimated_delivery=day(-1))
    ctx.create(reference="LATER", estimated_delivery=day(10))
    soon = ctx.create(reference="SOON", estimated_delivery=day(2))
    ctx.move(soon, "ready_for_dispatch")
    flagged = ctx.create(reference="MARKED", estimated_delivery=day(10))
    ctx.move(
        flagged,
        "ready_for_dispatch",
        "booked",
        "pickup_scheduled",
        "picked_up",
        "in_transit",
        "delayed",
    )
    held = ctx.create(reference="HELD")
    ctx.move(
        held,
        "ready_for_dispatch",
        "booked",
        "pickup_scheduled",
        "picked_up",
        "in_transit",
        "customs_hold",
    )
    assert refs(ctx.client, flag="delayed") == ["LATE", "MARKED"]
    assert refs(ctx.client, flag="at_risk") == ["HELD", "SOON"]
    assert refs(ctx.client, flag="pending_pickup") == ["SOON"]
    assert refs(ctx.client, flag="in_transit") == []


def test_project_limited_user_cannot_reach_other_projects(ctx):
    hidden = ctx.create(reference="HIDDEN")
    mine = ctx.client.post(f"{API}/projects", json={"name": "Mine"}).json()["id"]
    visible = ctx.create(reference="VISIBLE", project_id=mine)
    roles = ctx.client.get(f"{API}/roles").json()["items"]
    manager = next(r["id"] for r in roles if r["template_key"] == "ops_manager")
    created = ctx.client.post(
        f"{API}/users",
        json={
            "email": "limited@example.com",
            "full_name": "L",
            "role_id": manager,
            "all_projects": False,
            "project_ids": [mine],
        },
    ).json()
    password = created["temporary_password"]
    login(ctx.client, "limited@example.com", password)
    ctx.client.post(
        f"{API}/auth/password",
        json={"current_password": password, "new_password": "A-much-longer-pass"},
    )

    assert refs(ctx.client) == ["VISIBLE"]
    url = f"{API}/shipments/{hidden['id']}"
    assert ctx.client.get(url).status_code == 404
    assert ctx.client.patch(url, json={"version": 1}).status_code == 404
    assert ctx.client.delete(url).status_code == 404
    move = {"to": "cancelled", "version": 1}
    assert ctx.client.post(f"{url}/status", json=move).status_code == 404
    assert ctx.client.post(f"{url}/notes", json={"body": "x"}).status_code == 404
    assert ctx.client.put(f"{url}/costs", json={"version": 1, "costs": []}).status_code == 404
    assert ctx.client.post(f"{API}/shipments", json=ctx.body(reference="N")).status_code == 404
    r = ctx.client.patch(
        f"{API}/shipments/{visible['id']}", json={"version": 1, "project_id": ctx.project}
    )
    assert r.status_code == 404


def test_other_organization_is_404_and_writes_are_audited(ctx, db_session):
    shipment = ctx.create()
    ctx.move(shipment, "ready_for_dispatch")
    set_context(db_session, org_id=ctx.org.id)
    actions = sorted(
        a.action
        for a in db_session.scalars(select(AuditLog).where(AuditLog.entity_type == "shipment"))
    )
    assert actions == ["create", "status_change"]
    other = factories.make_org("Org B")
    factories.make_user(other, "org_admin", email="b@example.com")
    login(ctx.client, "b@example.com")
    assert ctx.client.get(f"{API}/shipments/{shipment['id']}").status_code == 404
    assert refs(ctx.client) == []


def test_changing_or_clearing_the_carrier_drops_the_old_service(ctx):
    first, second = make_carrier(ctx.client, "AAA"), make_carrier(ctx.client, "BBB")
    service = ctx.client.post(
        f"{API}/carriers/{first}/services",
        json={"name": "S", "mode": "road", "service_level": "standard", "transit_days": 2},
    ).json()["id"]
    for index, new_carrier in enumerate((second, None)):
        shipment = ctx.create(reference=f"C-{index}", carrier_id=first, carrier_service_id=service)
        r = ctx.client.patch(
            f"{API}/shipments/{shipment['id']}", json={"version": 1, "carrier_id": new_carrier}
        )
        assert r.status_code == 200, r.text
        assert r.json()["carrier_id"] == new_carrier and r.json()["carrier_service_id"] is None
