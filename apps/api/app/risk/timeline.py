"""When each step of a shipment should have happened, from the carrier's transit days."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from uuid import UUID


@dataclass(frozen=True)
class Seen:
    """A tracking event, as far as the rules care."""

    id: UUID
    code: str
    at: datetime


@dataclass(frozen=True)
class Step:
    code: str
    due: date
    met_at: datetime | None


# How far along an event shows the shipment to be. A later event also proves the earlier steps.
_REACHED = {
    "picked_up": 1,
    "departed": 2,
    "arrived_at_facility": 3,
    "customs_hold": 3,
    "customs_released": 3,
    "out_for_delivery": 3,
    "delivery_attempted": 3,
    "delivered": 4,
}


def collected(events: list[Seen]) -> bool:
    """Whether the events show the carrier ever had the goods."""
    return any(e.code in _REACHED for e in events)


def expected(
    planned_pickup: date | None, transit_days: int | None, events: list[Seen]
) -> list[Step]:
    if transit_days is None:
        return []
    pickups = [e.at for e in events if e.code == "picked_up"]
    start = min(pickups).astimezone(UTC).date() if pickups else planned_pickup
    if start is None:
        return []

    def step(code: str, rank: int, due: date) -> Step:
        met = [e.at for e in events if _REACHED.get(e.code, 0) >= rank]
        return Step(code, due, min(met, default=None))

    steps = [
        step("picked_up", 1, planned_pickup or start),
        step("on_the_way", 2, start + timedelta(days=min(1, transit_days))),
    ]
    if transit_days >= 3:
        steps.append(step("halfway", 3, start + timedelta(days=(transit_days + 1) // 2)))
    steps.append(step("delivered", 4, start + timedelta(days=transit_days)))
    return steps
