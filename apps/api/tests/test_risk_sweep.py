import subprocess
import sys
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

from sqlalchemy import select

from app.db import SessionLocal, set_context
from app.documents import worker
from app.documents.worker import WorkerSession
from app.risk.models import RiskSettings
from app.risk.sweep import sweep_one
from app.shipments.models import Shipment
from app.tracking import service as tracking
from app.tracking.schemas import EventIn
from tests.test_risk_assessment import history, row

API_DIR = Path(__file__).resolve().parents[1]


def later(**delta) -> datetime:
    return datetime.now(UTC) + timedelta(seconds=5, **delta)


def on_the_way(ctx, **extra):
    shipment = ctx.create(**extra)
    ctx.move(shipment, "ready_for_dispatch", "booked", "pickup_scheduled", "picked_up")
    ctx.move(shipment, "in_transit")
    return shipment


def test_a_shipment_that_went_quiet_is_flagged_by_the_sweep(ctx):
    shipment = on_the_way(ctx)
    assert row(ctx, shipment).risk_level == "low"
    assert sweep_one(WorkerSession, later(days=3))
    current = row(ctx, shipment)
    assert (current.risk_level, current.risk_stale) == ("medium", True)
    assert [a.trigger for a in history(ctx, shipment)] == ["sweep"]


def test_an_organization_is_swept_once_per_interval(two_orgs):
    now = later()
    assert sweep_one(WorkerSession, now)
    assert sweep_one(WorkerSession, now)
    assert not sweep_one(WorkerSession, now)
    assert not sweep_one(WorkerSession, now + timedelta(minutes=14))
    assert sweep_one(WorkerSession, now + timedelta(minutes=15))


def test_two_sweepers_do_not_take_the_same_organization(two_orgs):
    a, b = two_orgs
    with SessionLocal() as db:
        set_context(db, org_id=a.id)
        db.scalar(select(RiskSettings).with_for_update())  # another sweeper holds it
        assert sweep_one(WorkerSession, later())
        assert not sweep_one(WorkerSession, later())


def test_the_sweep_skips_delivered_and_deleted_shipments(ctx):
    delivered = on_the_way(ctx, reference="DONE")
    ctx.move(delivered, "out_for_delivery", "delivered")
    draft = ctx.create(reference="DRAFT")
    before = [row(ctx, s).risk_checked_at for s in (delivered, draft)]
    assert sweep_one(WorkerSession, later(days=3))
    assert [row(ctx, s).risk_checked_at for s in (delivered, draft)] == before


def test_a_sweep_waits_for_an_event_in_progress(ctx):
    shipment = on_the_way(ctx)
    ctx.move(shipment, "out_for_delivery")
    with SessionLocal() as db:
        set_context(db, org_id=ctx.org.id)
        locked = db.get_one(Shipment, UUID(shipment["id"]), with_for_update=True)
        delivery = EventIn(code="delivered", event_time=datetime.now(UTC), source="simulator")
        tracking.ingest(db, locked, delivery, actor_id=None)
        sweep = threading.Thread(target=sweep_one, args=(WorkerSession, later(days=3)))
        sweep.start()
        sweep.join(timeout=2)
        assert sweep.is_alive()
        db.commit()
    sweep.join(timeout=30)
    current = row(ctx, shipment)
    assert (current.status, current.risk_level, current.risk_stale) == ("delivered", None, False)


def test_a_failing_sweep_does_not_stop_document_reading(monkeypatch):
    read = []

    def broken(_sessions):
        raise RuntimeError("database gone")

    monkeypatch.setattr(worker, "sweep_one", broken)
    monkeypatch.setattr(worker, "process_one", lambda: read.append(1) or False)
    assert worker.run_once() is False
    assert read == [1]


def test_the_worker_process_can_sweep_on_its_own(ctx):
    """The API is not loaded there, so the worker must register every table it touches."""
    shipment = on_the_way(ctx)
    run = (
        "from app.documents.worker import WorkerSession; from app.risk.sweep import sweep_one; "
        "assert sweep_one(WorkerSession)"
    )
    before = row(ctx, shipment).risk_checked_at
    done = subprocess.run(
        [sys.executable, "-c", run], cwd=API_DIR, capture_output=True, text=True, timeout=60
    )
    assert done.returncode == 0, done.stderr[-2000:]
    assert "risk check failed" not in done.stderr
    assert row(ctx, shipment).risk_checked_at > before
