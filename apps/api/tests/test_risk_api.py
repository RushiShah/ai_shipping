from datetime import UTC, datetime, timedelta
from uuid import UUID

from app.db import SessionLocal, set_context
from app.risk import service
from tests import factories
from tests.helpers import API, code, login
from tests.test_risk_assessment import in_exception, today


def risk_list(client, **params) -> list[dict]:
    response = client.get(f"{API}/risk", params=params)
    assert response.status_code == 200, response.text
    return response.json()["items"]


def sweep(ctx, **later) -> None:
    with SessionLocal() as db:
        service.check_organization(db, ctx.org.id, datetime.now(UTC) + timedelta(**later))


def on_the_way(ctx, **extra):
    shipment = ctx.create(**extra)
    ctx.move(shipment, "ready_for_dispatch", "booked", "pickup_scheduled", "picked_up")
    ctx.move(shipment, "in_transit")
    return shipment


def member(ctx, role: str) -> None:
    factories.make_user(ctx.org, role, email=f"{role}@example.com")
    login(ctx.client, f"{role}@example.com")


def with_service(ctx, transit_days: int = 5) -> dict:
    carrier = ctx.client.post(
        f"{API}/carriers", json={"name": "Meridian", "code": "MRD", "modes": ["road"]}
    ).json()["id"]
    added = ctx.client.post(
        f"{API}/carriers/{carrier}/services",
        json={
            "name": "Road",
            "mode": "road",
            "service_level": "standard",
            "transit_days": transit_days,
        },
    )
    assert added.status_code == 201, added.text
    return {"carrier_id": carrier, "carrier_service_id": added.json()["id"]}


def test_the_risk_list_is_highest_first_and_explains_each_row(ctx):
    in_exception(ctx, reference="HELD")
    on_the_way(ctx, reference="FINE")
    worse = in_exception(ctx, reference="WORSE", mode="air")
    sweep(ctx, hours=36)  # air is stale after 24 hours, road after 48
    rows = risk_list(ctx.client)
    assert [(r["reference"], r["score"], r["level"]) for r in rows] == [
        ("WORSE", 70, "high"),
        ("HELD", 40, "medium"),
    ]
    top = rows[0]
    assert top["id"] == worse["id"] and top["main_reason"] == "The shipment is marked exception"
    assert top["last_event_source"] == "manual" and top["last_event_at"]
    assert top["confidence"] == "low" and top["stale"] is True  # no timeline and quiet
    assert [r["reference"] for r in risk_list(ctx.client, level="high")] == ["WORSE"]
    assert [r["reference"] for r in risk_list(ctx.client, stale=True)] == ["WORSE"]


def test_a_delayed_shipment_is_not_also_at_risk(ctx):
    in_exception(ctx, estimated_delivery=str(today() - timedelta(days=1)))
    assert ctx.client.get(f"{API}/shipments", params={"flag": "at_risk"}).json()["total"] == 0
    assert risk_list(ctx.client) == []  # delayed, not a warning, and still reporting


def test_stale_is_reported_without_delayed(ctx):
    shipment = on_the_way(ctx)
    sweep(ctx, days=3)
    detail = ctx.get(shipment)
    assert (detail["risk_stale"], detail["is_delayed"], detail["is_at_risk"]) == (True, False, True)
    listed = ctx.client.get(f"{API}/shipments", params={"flag": "stale"}).json()["items"]
    assert [s["id"] for s in listed] == [shipment["id"]]


def test_shipment_detail_shows_timeline_states_and_evidence(ctx):
    shipment = on_the_way(ctx, planned_pickup=str(today() - timedelta(days=4)), **with_service(ctx))
    sweep(ctx)
    detail = ctx.get(shipment)
    # Picked up today, so later steps count from today and only the pickup step was judged.
    assert [(s["code"], s["state"]) for s in detail["timeline"]] == [
        ("picked_up", "done"),
        ("on_the_way", "done"),
        ("halfway", "due"),
        ("delivered", "due"),
    ]
    booked = ctx.create(
        reference="LATE-PICKUP",
        planned_pickup=str(today() - timedelta(days=4)),
        carrier_id=detail["carrier_id"],
        carrier_service_id=detail["carrier_service_id"],
    )
    ctx.move(booked, "ready_for_dispatch", "booked")
    late = ctx.get(booked)
    assert late["timeline"][0]["state"] == "missed"
    assert late["risk"]["level"] == "medium" and late["risk"]["confidence"] == "high"
    assert late["risk"]["factors"][0]["evidence"]["step"] == "picked_up"
    assert [a["level"] for a in late["assessments"]] == ["medium"]


def test_a_draft_has_no_risk_or_timeline(ctx):
    detail = ctx.create(planned_pickup=str(today()), **with_service(ctx))
    assert (detail["risk"], detail["timeline"], detail["assessments"]) == (None, [], [])
    assert detail["risk_level"] is None and detail["is_at_risk"] is False


def test_risk_needs_shipments_view(ctx):
    factories.make_custom_role_user(ctx.org, "none@example.com", {"carriers:view"})
    login(ctx.client, "none@example.com")
    for path in ("/risk", "/risk/record"):
        assert ctx.client.get(API + path).status_code == 403


def test_project_limits_apply_to_list_record_and_counts(ctx):
    delivered = in_exception(ctx, reference="DONE", estimated_delivery=str(today()))
    ctx.move(delivered, "in_transit", "out_for_delivery", "delivered")
    in_exception(ctx, reference="HELD")
    member(ctx, "viewer")
    assert len(risk_list(ctx.client)) == 1
    assert ctx.client.get(f"{API}/risk/record").json()["warned"] == 1
    other = factories.add_project(ctx.org, "Elsewhere")
    factories.limit_to_projects(ctx.org, "viewer@example.com", [other])
    assert risk_list(ctx.client) == []
    assert ctx.client.get(f"{API}/risk/record").json()["warned"] == 0
    counts = ctx.client.get(f"{API}/dashboard").json()["counts"]
    assert (counts["at_risk"], counts["stale"]) == (0, 0)


def test_another_organizations_shipment_reads_as_404(ctx):
    shipment = in_exception(ctx)
    org = factories.make_org("Org B")
    factories.make_user(org, "org_admin", email="b@example.com")
    login(ctx.client, "b@example.com")
    assert risk_list(ctx.client) == []
    assert ctx.client.get(f"{API}/shipments/{shipment['id']}").status_code == 404


def _set_due(ctx, shipment, days_ago: int) -> None:
    from app.shipments.models import Shipment

    with SessionLocal() as db:
        set_context(db, org_id=ctx.org.id)
        row = db.get_one(Shipment, UUID(shipment["id"]))
        row.estimate_at_pickup = today() - timedelta(days=days_ago)
        db.commit()


def test_the_record_counts_only_warnings_made_by_the_due_date(ctx):
    def deliver(shipment):
        ctx.move(shipment, "in_transit", "out_for_delivery", "delivered")

    on_time = in_exception(ctx, reference="WARNED-ON-TIME", estimated_delivery=str(today()))
    deliver(on_time)
    late = in_exception(ctx, reference="WARNED-TOO-LATE")
    deliver(late)
    _set_due(ctx, late, 3)  # its only warning came after this date
    unwarned = on_the_way(ctx, reference="UNWARNED")
    ctx.move(unwarned, "out_for_delivery", "delivered")
    _set_due(ctx, unwarned, 1)
    assert ctx.client.get(f"{API}/risk/record").json() == {
        "warned": 1,
        "warned_late": 0,
        "late": 2,
        "late_unwarned": 2,
        "median_notice_days": None,
    }


def test_the_record_reports_notice_and_ignores_seeded_history(ctx):
    shipment = in_exception(ctx)
    ctx.move(shipment, "in_transit", "out_for_delivery", "delivered")
    _set_due(ctx, shipment, 0)
    from sqlalchemy import update

    from app.shipments.models import Shipment
    from app.tracking.models import ShipmentEvent

    with SessionLocal() as db:
        set_context(db, org_id=ctx.org.id)
        row = db.get_one(Shipment, UUID(shipment["id"]))
        row.estimate_at_pickup = today() + timedelta(days=2)
        row.actual_delivery = today() + timedelta(days=4)
        db.commit()
    record = ctx.client.get(f"{API}/risk/record").json()
    assert (record["warned_late"], record["median_notice_days"]) == (1, 2)
    with SessionLocal() as db:
        set_context(db, org_id=ctx.org.id)
        db.execute(
            update(ShipmentEvent).where(ShipmentEvent.code == "delivered").values(source="seed")
        )
        db.commit()
    assert ctx.client.get(f"{API}/risk/record").json()["late"] == 0


def test_only_an_administrator_changes_stale_limits(ctx):
    current = ctx.client.get(f"{API}/organization").json()["stale_hours"]
    assert current == {"parcel": 24, "road": 48, "air": 24, "ocean": 120}
    shipment = on_the_way(ctx)
    saved = ctx.client.patch(f"{API}/organization", json={"stale_hours": {"road": 1}})
    assert saved.status_code == 200 and saved.json()["stale_hours"] == current | {"road": 1}
    with SessionLocal() as db:  # saving schedules a fresh check
        from sqlalchemy import select

        from app.risk.models import RiskSettings

        set_context(db, org_id=ctx.org.id)
        assert db.scalar(select(RiskSettings.next_run_at)) <= datetime.now(UTC)
    sweep(ctx, hours=2)
    assert ctx.get(shipment)["risk_stale"] is True
    for bad in ({"road": 0}, {"road": 721}, {"rail": 5}):
        response = ctx.client.patch(f"{API}/organization", json={"stale_hours": bad})
        assert response.status_code == 422, bad
    member(ctx, "ops_manager")
    refused = ctx.client.patch(f"{API}/organization", json={"stale_hours": {"road": 2}})
    assert refused.status_code == 403 and code(refused) == "forbidden"


def test_dashboard_counts_match_the_filtered_list(ctx):
    on_the_way(ctx, reference="QUIET")
    in_exception(ctx, reference="HELD")
    sweep(ctx, days=3)
    counts = ctx.client.get(f"{API}/dashboard").json()["counts"]
    for name in ("at_risk", "stale"):
        listed = ctx.client.get(f"{API}/shipments", params={"flag": name}).json()["total"]
        assert counts[name] == listed > 0, name


def test_the_record_ignores_deliveries_nothing_was_watching(ctx):
    from sqlalchemy import update

    from app.shipments.models import Shipment

    shipment = on_the_way(ctx)
    ctx.move(shipment, "out_for_delivery", "delivered")
    _set_due(ctx, shipment, 1)
    assert ctx.client.get(f"{API}/risk/record").json()["late"] == 1
    with SessionLocal() as db:  # as a delivery made before risk checks existed
        set_context(db, org_id=ctx.org.id)
        db.execute(update(Shipment).values(risk_checked_at=None))
        db.commit()
    assert ctx.client.get(f"{API}/risk/record").json()["late"] == 0
