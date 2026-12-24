from datetime import UTC, date, datetime, timedelta
from uuid import UUID

from sqlalchemy import event, select

from app.db import SessionLocal, engine, set_context
from app.risk import rules, service
from app.risk.models import RiskAssessment
from app.shipments.models import Shipment
from app.tracking import service as tracking
from app.tracking.schemas import EventIn
from tests import factories
from tests.helpers import API


def today() -> date:
    return datetime.now(UTC).date()


def row(ctx, shipment) -> Shipment:
    with SessionLocal() as db:
        set_context(db, org_id=ctx.org.id)
        return db.get_one(Shipment, UUID(shipment["id"]))


def history(ctx, shipment) -> list[RiskAssessment]:
    with SessionLocal() as db:
        set_context(db, org_id=ctx.org.id)
        return list(
            db.scalars(
                select(RiskAssessment)
                .where(RiskAssessment.shipment_id == UUID(shipment["id"]))
                .order_by(RiskAssessment.assessed_at)
            )
        )


def check(ctx, shipment, later: timedelta = timedelta()) -> None:
    with SessionLocal() as db:
        set_context(db, org_id=ctx.org.id)
        locked = db.get_one(Shipment, UUID(shipment["id"]), with_for_update=True)
        service.assess(db, locked, datetime.now(UTC) + later, "sweep")
        db.commit()


def ingest(ctx, shipment, **event):
    with SessionLocal() as db:
        set_context(db, org_id=ctx.org.id)
        locked = db.get_one(Shipment, UUID(shipment["id"]), with_for_update=True)
        tracking.ingest(db, locked, EventIn(source="simulator", **event), actor_id=None)
        db.commit()


def in_exception(ctx, **extra):
    shipment = ctx.create(**extra)
    ctx.move(shipment, "ready_for_dispatch", "booked", "pickup_scheduled", "picked_up", "exception")
    return shipment


def test_an_exception_event_makes_a_shipment_at_risk_with_evidence(ctx):
    shipment = in_exception(ctx)
    current = row(ctx, shipment)
    assert (current.risk_level, current.risk_score) == ("medium", 40)
    factor = current.risk["factors"][0]
    events = {e["id"]: e["code"] for e in ctx.get(shipment)["events"]}
    assert events[factor["evidence"]["event_id"]] == "exception"
    assert [a.level for a in history(ctx, shipment)] == ["medium"]


def test_a_duplicate_event_adds_nothing(ctx):
    shipment = ctx.create()
    ctx.move(shipment, "ready_for_dispatch", "booked", "pickup_scheduled")
    event = {"code": "exception", "event_time": datetime.now(UTC), "external_id": "x1"}
    ingest(ctx, shipment, **event)
    first = row(ctx, shipment).risk_checked_at
    ingest(ctx, shipment, **event)
    assert row(ctx, shipment).risk_checked_at == first
    assert len(history(ctx, shipment)) == 1


def test_history_grows_only_when_the_finding_changes(ctx):
    shipment = in_exception(ctx)
    check(ctx, shipment, timedelta(hours=24))
    assert len(history(ctx, shipment)) == 1
    check(ctx, shipment, timedelta(hours=72))  # now stale as well
    assert [a.level for a in history(ctx, shipment)] == ["medium", "high"]
    assert row(ctx, shipment).risk_stale is True


def test_delivery_clears_the_current_risk_and_keeps_history(ctx):
    shipment = in_exception(ctx)
    ctx.move(shipment, "in_transit", "out_for_delivery", "delivered")
    current = row(ctx, shipment)
    assert (current.risk_level, current.risk_stale, current.risk) == (None, False, None)
    assert history(ctx, shipment)


def test_checking_does_not_change_version_or_updated_at(ctx):
    shipment = in_exception(ctx)
    before = row(ctx, shipment)
    check(ctx, shipment, timedelta(hours=72))
    after = row(ctx, shipment)
    assert (after.version, after.updated_at) == (before.version, before.updated_at)


def test_editing_the_estimate_rechecks(ctx):
    shipment = ctx.create(estimated_delivery=str(today() + timedelta(days=30)))
    ctx.move(shipment, "ready_for_dispatch", "booked")
    assert row(ctx, shipment).risk_level == "low"
    assert history(ctx, shipment) == []
    response = ctx.client.patch(
        f"{API}/shipments/{shipment['id']}",
        json={
            "version": ctx.get(shipment)["version"],
            "estimated_delivery": str(today() + timedelta(days=1)),
        },
    )
    assert response.status_code == 200, response.text
    assert row(ctx, shipment).risk_level == "medium"
    assert [a.trigger for a in history(ctx, shipment)] == ["edit"]


def test_a_failing_check_does_not_reject_the_event(ctx, monkeypatch, caplog):
    quoted = "".join(["sec", "ret value"])  # a database error quotes values like this

    def broken(_inputs):
        raise ValueError(quoted)

    monkeypatch.setattr(service, "evaluate", broken)
    shipment = in_exception(ctx)
    assert ctx.get(shipment)["status"] == "exception"
    assert "risk check failed" in caplog.text
    assert quoted not in caplog.text


def _delivered_late(ctx, project_id, carrier_id, number: int) -> None:
    with SessionLocal() as db:
        set_context(db, org_id=ctx.org.id)
        db.add_all(
            Shipment(
                organization_id=ctx.org.id,
                project_id=project_id,
                carrier_id=carrier_id,
                reference=f"OLD-{project_id}-{i}",
                mode="road",
                status="delivered",
                origin_city="Pune",
                origin_country="IN",
                destination_city="Dubai",
                destination_country="AE",
                estimated_delivery=today() - timedelta(days=20),
                actual_delivery=today() - timedelta(days=10),
                data_origin="manual",
            )
            for i in range(number)
        )
        db.commit()


def test_carrier_record_uses_only_the_shipments_project(ctx):
    carrier = ctx.client.post(
        f"{API}/carriers", json={"name": "Slow", "code": "SLOW", "modes": ["road"]}
    ).json()["id"]
    other = factories.add_project(ctx.org, "Other")
    _delivered_late(ctx, other, UUID(carrier), 10)
    shipment = in_exception(ctx, carrier_id=carrier)
    assert row(ctx, shipment).risk_score == 40
    _delivered_late(ctx, UUID(ctx.project), UUID(carrier), 10)
    check(ctx, shipment)
    current = row(ctx, shipment)
    assert current.risk_score == 50
    assert current.risk["factors"][-1]["evidence"] == {"on_time": 0, "delivered": 10}


def test_one_bad_shipment_does_not_stop_the_organization_check(ctx, monkeypatch):
    bad = in_exception(ctx, reference="BAD", mode="air")
    good = in_exception(ctx, reference="GOOD")

    def flaky(inputs):
        if inputs.mode == "air":
            raise ValueError("boom")
        return rules.evaluate(inputs)

    monkeypatch.setattr(service, "evaluate", flaky)
    later = datetime.now(UTC) + timedelta(hours=72)
    with SessionLocal() as db:
        assert service.check_organization(db, ctx.org.id, later) == 1
    assert row(ctx, good).risk_level == "high"
    assert row(ctx, bad).risk_level == "medium"


def test_the_stored_stale_limit_overrides_the_default(ctx):
    shipment = in_exception(ctx)
    with SessionLocal() as db:
        set_context(db, org_id=ctx.org.id)
        db.scalar(select(service.RiskSettings)).stale_hours = {"road": 1}
        db.commit()
    check(ctx, shipment, timedelta(hours=2))
    assert row(ctx, shipment).risk_stale is True


def test_a_bulk_check_does_not_query_once_per_shipment(ctx):
    """Seeding and simulating check every shipment while someone waits."""
    shipments = [in_exception(ctx, reference=f"BULK-{i}") for i in range(6)]
    statements: list[str] = []

    def note(_conn, _cursor, statement, *_):
        statements.append(statement)

    later = datetime.now(UTC) + timedelta(hours=72)
    event.listen(engine, "before_cursor_execute", note)
    try:
        with SessionLocal() as db:
            assert service.check_organization(db, ctx.org.id, later, commit=False) == 6
            db.commit()
    finally:
        event.remove(engine, "before_cursor_execute", note)
    assert len(statements) <= 12, statements
    assert {row(ctx, s).risk_level for s in shipments} == {"high"}
    assert [len(history(ctx, s)) for s in shipments] == [2] * 6


def test_a_bulk_check_survives_one_bad_shipment(ctx, monkeypatch):
    bad = in_exception(ctx, reference="BAD", mode="air")
    good = in_exception(ctx, reference="GOOD")

    def flaky(inputs):
        if inputs.mode == "air":
            raise ValueError("boom")
        return rules.evaluate(inputs)

    monkeypatch.setattr(service, "evaluate", flaky)
    later = datetime.now(UTC) + timedelta(hours=72)
    with SessionLocal() as db:
        assert service.check_organization(db, ctx.org.id, later, commit=False) == 1
        db.commit()
    assert row(ctx, good).risk_level == "high"
    assert row(ctx, bad).risk_level == "medium"


def test_history_records_a_new_status_behind_the_same_rule(ctx):
    shipment = ctx.create()
    ctx.move(shipment, "ready_for_dispatch", "booked", "pickup_scheduled", "picked_up")
    ctx.move(shipment, "in_transit", "customs_hold", "exception")
    texts = [a.factors[0]["text"] for a in history(ctx, shipment)]
    assert texts == ["The shipment is marked customs hold", "The shipment is marked exception"]


def test_moving_project_drops_the_old_projects_carrier_figures(ctx):
    carrier = ctx.client.post(
        f"{API}/carriers", json={"name": "Slow", "code": "SLOW", "modes": ["road"]}
    ).json()["id"]
    _delivered_late(ctx, UUID(ctx.project), UUID(carrier), 10)
    shipment = in_exception(ctx, carrier_id=carrier)
    assert row(ctx, shipment).risk_score == 50
    other = factories.add_project(ctx.org, "Other")
    moved = ctx.client.patch(
        f"{API}/shipments/{shipment['id']}",
        json={"version": ctx.get(shipment)["version"], "project_id": str(other)},
    )
    assert moved.status_code == 200, moved.text
    detail = moved.json()
    assert detail["risk"]["score"] == 40
    shown = [f["code"] for a in detail["assessments"] for f in a["factors"]]
    assert "carrier_record" not in shown and "problem_status" in shown
