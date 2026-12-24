"""Moves demo shipments forward with invented carrier events. Source is always "simulator"."""

import random
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.demo.data import locate
from app.shipments import status
from app.shipments.models import Shipment
from app.tracking import service as tracking
from app.tracking.schemas import EventIn

SHIPMENTS_PER_STEP = 5

# What usually happens next, with relative likelihood.
NEXT: dict[str, dict[str, int]] = {
    "ready_for_dispatch": {"booked": 1},
    "booked": {"pickup_scheduled": 1},
    "pickup_scheduled": {"picked_up": 9, "exception": 1},
    "picked_up": {"in_transit": 1},
    "in_transit": {
        "at_facility": 35,
        "out_for_delivery": 35,
        "delayed": 14,
        "customs_hold": 12,
        "exception": 4,
    },
    "at_facility": {"in_transit": 50, "out_for_delivery": 35, "delayed": 10, "customs_hold": 5},
    "customs_hold": {"in_transit": 70, "at_facility": 20, "delayed": 10},
    "delayed": {"in_transit": 50, "at_facility": 20, "out_for_delivery": 30},
    "exception": {"in_transit": 70, "delayed": 25, "returned": 5},
    "out_for_delivery": {"delivered": 82, "delivery_attempted": 15, "exception": 3},
    "delivery_attempted": {"out_for_delivery": 75, "delivered": 20, "returned": 5},
    "damaged": {"returned": 1},
}


def advance(db: Session, org_id: UUID, steps: int, seed: int) -> int:
    """Add up to `steps * SHIPMENTS_PER_STEP` events. The caller commits."""
    total = 0
    for step in range(steps):
        rng = random.Random(f"{seed}:{step}")
        candidates = list(
            db.scalars(
                select(Shipment.id)
                .where(
                    Shipment.organization_id == org_id,
                    Shipment.deleted_at.is_(None),
                    Shipment.status.in_(sorted(NEXT)),
                )
                .order_by(Shipment.reference)
            )
        )
        for shipment_id in rng.sample(candidates, min(SHIPMENTS_PER_STEP, len(candidates))):
            shipment = db.scalars(
                select(Shipment)
                .where(Shipment.id == shipment_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            ).one()
            options = NEXT[shipment.status]
            target = rng.choices(list(options), weights=list(options.values()))[0]
            arriving = target in ("out_for_delivery", "delivered", "delivery_attempted")
            city, country = (
                (shipment.destination_city, shipment.destination_country)
                if arriving
                else (shipment.origin_city, shipment.origin_country)
            )
            now = datetime.now(UTC)
            if shipment.status_event_time:
                now = max(now, shipment.status_event_time)
            result = tracking.ingest(
                db,
                shipment,
                EventIn(
                    code=status.event_code(target),
                    event_time=now,
                    source="simulator",
                    city=city if locate(city, country) else "",
                    country=country,
                    description=f"Simulated: {target.replace('_', ' ')}",
                    external_id=f"sim-{shipment.id}-{shipment.version}",
                ),
                actor_id=None,
            )
            total += result.applied
    return total
