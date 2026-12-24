"""Checks one shipment against the rules and keeps the result."""

import logging
import traceback
from collections.abc import Mapping
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.carriers.models import CarrierService
from app.db import set_context
from app.risk.models import RiskAssessment, RiskSettings
from app.risk.rules import STALE_HOURS, Inputs, Result, evaluate
from app.risk.timeline import Seen
from app.shipments import repository as repo
from app.shipments import status
from app.shipments.models import Shipment
from app.tracking.models import ShipmentEvent

log = logging.getLogger("app.risk")

# (project, carrier) -> (on time, delivered), so one sweep counts each pair once.
CarrierRecords = dict[tuple[UUID, UUID], tuple[int, int]]


def events_seen(db: Session, shipment_id: UUID) -> list[Seen]:
    rows = db.execute(
        select(ShipmentEvent.id, ShipmentEvent.code, ShipmentEvent.event_time).where(
            ShipmentEvent.shipment_id == shipment_id
        )
    )
    return [Seen(*row) for row in rows]


def stale_limits(db: Session, org_id: UUID) -> dict[str, int]:
    stored = db.scalar(
        select(RiskSettings.stale_hours).where(RiskSettings.organization_id == org_id)
    )
    return STALE_HOURS | (stored or {})


def save_stale_limits(db: Session, org_id: UUID, limits: Mapping[Any, int]) -> None:
    """Keep the new limits and have the next sweep apply them."""
    row = db.scalars(select(RiskSettings).where(RiskSettings.organization_id == org_id)).one()
    row.stale_hours = {**row.stale_hours, **limits}
    row.next_run_at = datetime.now(UTC)
    db.flush()


def transit_days(db: Session, shipment: Shipment) -> int | None:
    if shipment.carrier_service_id is None:
        return None
    return db.scalar(
        select(CarrierService.transit_days).where(CarrierService.id == shipment.carrier_service_id)
    )


def _carrier_record(
    db: Session, shipment: Shipment, records: CarrierRecords
) -> tuple[int, int] | None:
    if shipment.carrier_id is None:
        return None
    key = (shipment.project_id, shipment.carrier_id)
    if key not in records:
        on_time, delivered = db.execute(
            select(func.count().filter(repo.ON_TIME), func.count().filter(repo.MEASURABLE)).where(
                Shipment.organization_id == shipment.organization_id,
                Shipment.project_id == shipment.project_id,
                Shipment.carrier_id == shipment.carrier_id,
                Shipment.deleted_at.is_(None),
            )
        ).one()
        records[key] = (on_time, delivered)
    return records[key]


def _finding(level: str, confidence: str, factors: list[dict]) -> tuple:
    return level, confidence, sorted(f["code"] for f in factors)


def _record(db: Session, shipment: Shipment, result: Result, now: datetime, trigger: str) -> None:
    factors = [asdict(f) for f in result.factors]
    window = result.window or (None, None)
    shipment.risk_level = result.level
    shipment.risk_score = result.score
    shipment.risk_stale = result.stale
    shipment.risk = {
        "confidence": result.confidence,
        "factors": factors,
        "window": [d.isoformat() for d in result.window] if result.window else None,
        "basis": result.basis,
    }
    last = db.scalar(
        select(RiskAssessment)
        .where(RiskAssessment.shipment_id == shipment.id)
        .order_by(RiskAssessment.assessed_at.desc())
        .limit(1)
    )
    if last is None and not factors:
        return
    if last and _finding(last.level, last.confidence, last.factors) == _finding(
        result.level, result.confidence, factors
    ):
        return
    db.add(
        RiskAssessment(
            organization_id=shipment.organization_id,
            shipment_id=shipment.id,
            assessed_at=now,
            level=result.level,
            score=result.score,
            confidence=result.confidence,
            factors=factors,
            window_from=window[0],
            window_to=window[1],
            basis=result.basis,
            trigger=trigger,
        )
    )


def assess(
    db: Session,
    shipment: Shipment,
    now: datetime,
    trigger: str,
    records: CarrierRecords | None = None,
) -> None:
    """Store the shipment's current risk. The caller must hold a row lock on `shipment`."""
    result = evaluate(
        Inputs(
            status=shipment.status,
            mode=shipment.mode,
            today=now.astimezone(UTC).date(),
            now=now,
            planned_pickup=shipment.planned_pickup,
            estimated_delivery=shipment.estimated_delivery,
            status_since=shipment.status_event_time,
            transit_days=transit_days(db, shipment),
            events=events_seen(db, shipment.id),
            stale_hours=stale_limits(db, shipment.organization_id)[shipment.mode],
            carrier_on_time=_carrier_record(db, shipment, {} if records is None else records),
        )
    )
    shipment.risk_checked_at = now
    if result is None:
        shipment.risk_level = shipment.risk_score = shipment.risk = None
        shipment.risk_stale = False
    else:
        _record(db, shipment, result, now, trigger)
    db.flush()


def assess_safely(
    db: Session,
    shipment: Shipment,
    now: datetime,
    trigger: str,
    records: CarrierRecords | None = None,
) -> bool:
    """`assess`, but a failure is logged and undone without losing the caller's work."""
    try:
        with db.begin_nested():
            assess(db, shipment, now, trigger, records)
    except Exception as error:
        # Where it failed, never the message: database errors quote the values involved.
        where = "".join(traceback.format_tb(error.__traceback__))
        log.error("risk check failed: %s\n%s", type(error).__name__, where)
        return False
    return True


def check_organization(
    db: Session, org_id: UUID, now: datetime, trigger: str = "sweep", *, commit: bool = True
) -> int:
    """Check every unfinished shipment, one transaction each, so only one row is ever locked.

    With `commit=False` everything stays in the caller's transaction (seeding and simulation).
    """
    set_context(db, org_id=org_id)
    ids = db.scalars(
        select(Shipment.id)
        .where(
            Shipment.organization_id == org_id,
            Shipment.deleted_at.is_(None),
            Shipment.status.not_in(sorted(status.FINAL | {"draft"})),
        )
        .order_by(Shipment.id)
    ).all()
    if commit:
        db.commit()
    records: CarrierRecords = {}
    checked = 0
    for shipment_id in ids:
        shipment = db.scalar(
            select(Shipment)
            .where(Shipment.id == shipment_id, Shipment.deleted_at.is_(None))
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if shipment is not None:
            checked += assess_safely(db, shipment, now, trigger, records)
        if commit:
            db.commit()
    return checked
