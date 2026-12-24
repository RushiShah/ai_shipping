"""The single way events enter the system: manual actions, the simulator and, later, carriers."""

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.risk import service as risk
from app.shipments import status
from app.shipments.models import Shipment, StatusHistory
from app.tracking.models import ShipmentEvent
from app.tracking.schemas import EventIn


@dataclass
class IngestResult:
    event: ShipmentEvent
    duplicate: bool
    applied: bool


def ingest(
    db: Session,
    shipment: Shipment,
    data: EventIn,
    actor_id: UUID | None,
    *,
    check: bool = True,
) -> IngestResult:
    """Record an event, apply its status if it is newer and allowed, then recheck the risk.

    The caller must hold a row lock on `shipment`. Bulk callers pass `check=False` and check once.
    """
    if data.external_id is not None:
        existing = db.scalar(
            select(ShipmentEvent).where(
                ShipmentEvent.organization_id == shipment.organization_id,
                ShipmentEvent.source == data.source,
                ShipmentEvent.external_id == data.external_id,
            )
        )
        if existing is not None:
            return IngestResult(existing, duplicate=True, applied=False)

    target = status.EVENT_STATUS.get(data.code)
    applied = bool(
        target
        and status.can_transition(shipment.status, target)
        and (shipment.status_event_time is None or data.event_time >= shipment.status_event_time)
    )
    event = ShipmentEvent(
        organization_id=shipment.organization_id,
        shipment_id=shipment.id,
        applied=applied,
        **data.model_dump(),
    )
    db.add(event)
    if applied and target:
        db.add(
            StatusHistory(
                organization_id=shipment.organization_id,
                shipment_id=shipment.id,
                from_status=shipment.status,
                to_status=target,
                changed_at=data.event_time,
                changed_by=actor_id,
                source=data.source,
            )
        )
        shipment.status = target
        shipment.status_event_time = data.event_time
        shipment.version += 1
        shipment.updated_at = datetime.now(UTC)
        if target == "picked_up":
            shipment.estimate_at_pickup = shipment.estimated_delivery
        if target == "delivered":
            shipment.actual_delivery = data.event_time.astimezone(UTC).date()
    db.flush()
    if check:
        risk.assess_safely(db, shipment, datetime.now(UTC), "event")
    return IngestResult(event, duplicate=False, applied=applied)
