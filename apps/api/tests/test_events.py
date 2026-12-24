from datetime import UTC, datetime, timedelta
from uuid import UUID

from app.db import SessionLocal, set_context
from app.shipments.models import Shipment
from app.tracking import service as tracking
from app.tracking.schemas import EventIn


def ingest(ctx, shipment, **event):
    with SessionLocal() as db:
        set_context(db, org_id=ctx.org.id)
        row = db.get_one(Shipment, UUID(shipment["id"]), with_for_update=True)
        result = tracking.ingest(db, row, EventIn(source="simulator", **event), actor_id=None)
        outcome = (result.duplicate, result.applied)
        db.commit()
        return outcome


def booked(ctx):
    shipment = ctx.create()
    ctx.move(shipment, "ready_for_dispatch", "booked")
    return shipment


def test_event_moves_status_and_duplicate_is_ignored(ctx):
    shipment = booked(ctx)
    event = {"code": "pickup_scheduled", "event_time": datetime.now(UTC), "external_id": "e1"}
    assert ingest(ctx, shipment, **event) == (False, True)
    assert ingest(ctx, shipment, **event) == (True, False)
    detail = ctx.get(shipment)
    assert detail["status"] == "pickup_scheduled" and len(detail["events"]) == 3


def test_older_or_impossible_event_is_kept_without_changing_status(ctx):
    shipment = booked(ctx)
    old = datetime.now(UTC) - timedelta(days=2)
    assert ingest(ctx, shipment, code="pickup_scheduled", event_time=old) == (False, False)
    assert ingest(ctx, shipment, code="delivered", event_time=datetime.now(UTC)) == (False, False)
    assert ingest(ctx, shipment, code="info", event_time=datetime.now(UTC)) == (False, False)
    detail = ctx.get(shipment)
    assert detail["status"] == "booked" and len(detail["events"]) == 5
    times = [e["event_time"] for e in detail["events"]]
    assert times == sorted(times)
