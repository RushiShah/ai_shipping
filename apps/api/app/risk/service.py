"""Checks one shipment against the rules and keeps the result."""

import logging
import traceback
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import distinct_on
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


@dataclass
class Known:
    """Facts loaded once for many shipments of one organization.

    `events` and `latest` are filled only when every shipment is already locked: loaded before
    the lock, they could miss an event that arrived in between.
    """

    stale: dict[str, int]
    transit: dict[UUID, int]
    records: CarrierRecords = field(default_factory=dict)
    events: dict[UUID, list[Seen]] | None = None
    latest: dict[UUID, RiskAssessment] | None = None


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


def _latest_assessment(db: Session, shipment_id: UUID) -> RiskAssessment | None:
    return db.scalar(
        select(RiskAssessment)
        .where(RiskAssessment.shipment_id == shipment_id)
        .order_by(RiskAssessment.assessed_at.desc())
        .limit(1)
    )


def _transit_by_service(db: Session, org_id: UUID) -> dict[UUID, int]:
    rows = db.execute(
        select(CarrierService.id, CarrierService.transit_days).where(
            CarrierService.organization_id == org_id
        )
    )
    return {row.id: row.transit_days for row in rows}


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
    # What each factor is about, but not ages or counts, which only tick upwards.
    about = sorted(
        (f["code"], f["evidence"].get("status") or f["evidence"].get("step") or "") for f in factors
    )
    return level, confidence, about


def _record(
    db: Session,
    shipment: Shipment,
    result: Result,
    last: RiskAssessment | None,
    now: datetime,
    trigger: str,
) -> None:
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
            # Kept so a carrier figure is not shown once the shipment moves project.
            basis=result.basis | {"project_id": str(shipment.project_id)},
            trigger=trigger,
        )
    )


def assess(
    db: Session, shipment: Shipment, now: datetime, trigger: str, known: Known | None = None
) -> None:
    """Store the shipment's current risk. The caller must hold a row lock on `shipment`.

    With `known.events` given, the caller flushes: many shipments go to the database at once.
    """
    bulk = known is not None and known.events is not None
    if known is None:
        days = transit_days(db, shipment)
        limits = stale_limits(db, shipment.organization_id)
        records: CarrierRecords = {}
    else:
        days = (
            known.transit.get(shipment.carrier_service_id) if shipment.carrier_service_id else None
        )
        limits, records = known.stale, known.records
    events = (
        known.events.get(shipment.id, [])
        if known is not None and known.events is not None
        else events_seen(db, shipment.id)
    )
    result = evaluate(
        Inputs(
            status=shipment.status,
            mode=shipment.mode,
            today=now.astimezone(UTC).date(),
            now=now,
            planned_pickup=shipment.planned_pickup,
            estimated_delivery=shipment.estimated_delivery,
            status_since=shipment.status_event_time,
            transit_days=days,
            events=events,
            stale_hours=limits[shipment.mode],
            carrier_on_time=_carrier_record(db, shipment, records),
        )
    )
    if result is not None:
        last = (
            known.latest.get(shipment.id)
            if known is not None and known.latest is not None
            else _latest_assessment(db, shipment.id)
        )
    shipment.risk_checked_at = now
    if result is None:
        shipment.risk_level = shipment.risk_score = shipment.risk = None
        shipment.risk_stale = False
    else:
        _record(db, shipment, result, last, now, trigger)
    if not bulk:
        db.flush()


def _log_failure(error: Exception) -> None:
    # Where it failed, never the message: database errors quote the values involved.
    where = "".join(traceback.format_tb(error.__traceback__))
    log.error("risk check failed: %s\n%s", type(error).__name__, where)


def assess_safely(
    db: Session, shipment: Shipment, now: datetime, trigger: str, known: Known | None = None
) -> bool:
    """`assess`, but a failure is logged and undone without losing the caller's work."""
    try:
        with db.begin_nested():
            assess(db, shipment, now, trigger, known)
    except Exception as error:
        _log_failure(error)
        return False
    return True


def check_organization(
    db: Session, org_id: UUID, now: datetime, trigger: str = "sweep", *, commit: bool = True
) -> int:
    """Check every unfinished shipment of an organization. Returns how many were checked.

    The sweep takes one transaction per shipment, so only one row is ever locked. With
    `commit=False` (seeding and simulation, while someone waits) everything stays in the
    caller's transaction and is loaded and saved together.
    """
    set_context(db, org_id=org_id)
    unfinished = select(Shipment).where(
        Shipment.organization_id == org_id,
        Shipment.deleted_at.is_(None),
        # A warning still showing is included whatever the status: the check that should
        # have cleared it may have failed.
        or_(
            Shipment.status.not_in(sorted(status.FINAL | {"draft"})),
            Shipment.risk_level.is_not(None),
            Shipment.risk_stale,
        ),
    )
    ids = db.scalars(unfinished.with_only_columns(Shipment.id).order_by(Shipment.id)).all()
    if not commit:
        return _check_together(db, org_id, ids, now, trigger)
    db.commit()
    known = Known(stale_limits(db, org_id), _transit_by_service(db, org_id))
    checked = 0
    for shipment_id in ids:
        shipment = db.scalar(
            select(Shipment)
            .where(Shipment.id == shipment_id, Shipment.deleted_at.is_(None))
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if shipment is not None:
            checked += assess_safely(db, shipment, now, trigger, known)
        db.commit()
    return checked


def _check_together(
    db: Session, org_id: UUID, ids: Sequence[UUID], now: datetime, trigger: str
) -> int:
    shipments = db.scalars(
        select(Shipment)
        .where(Shipment.id.in_(ids))
        .order_by(Shipment.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()
    events: dict[UUID, list[Seen]] = {}
    for row in db.execute(
        select(
            ShipmentEvent.shipment_id,
            ShipmentEvent.id,
            ShipmentEvent.code,
            ShipmentEvent.event_time,
        ).where(ShipmentEvent.shipment_id.in_(ids))
    ):
        events.setdefault(row.shipment_id, []).append(Seen(row.id, row.code, row.event_time))
    latest = db.scalars(
        select(RiskAssessment)
        .where(RiskAssessment.shipment_id.in_(ids))
        .ext(distinct_on(RiskAssessment.shipment_id))
        .order_by(RiskAssessment.shipment_id, RiskAssessment.assessed_at.desc())
    )
    known = Known(
        stale_limits(db, org_id),
        _transit_by_service(db, org_id),
        events=events,
        latest={a.shipment_id: a for a in latest},
    )
    checked = 0
    for shipment in shipments:
        # No savepoint: nothing is written until the end, so a failure leaves nothing to undo.
        try:
            assess(db, shipment, now, trigger, known)
            checked += 1
        except Exception as error:
            _log_failure(error)
    db.flush()
    return checked
