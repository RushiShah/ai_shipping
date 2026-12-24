"""Fixed, explainable delay-risk rules. No database: everything comes in as `Inputs`."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from app.risk.timeline import Seen, Step, collected, expected
from app.shipments import status

STALE_HOURS: dict[str, int] = {"parcel": 24, "road": 48, "air": 24, "ocean": 120}

HIGH, MEDIUM = 60, 30
PICKUP_SOON_DAYS = 2
LONG_WAIT = timedelta(hours=48)
POOR_ON_TIME, MIN_DELIVERIES = 0.7, 10

# Statuses in which the carrier holds the goods, so silence means something.
_WITH_CARRIER = frozenset(status.IN_TRANSIT) | {
    "customs_hold",
    "delayed",
    "exception",
    "delivery_attempted",
    "damaged",
}
_STEP_NAMES = {
    "picked_up": "Pickup",
    "on_the_way": "Departure",
    "halfway": "Halfway",
    "delivered": "Delivery",
}


@dataclass
class Inputs:
    status: str
    mode: str
    today: date
    now: datetime
    planned_pickup: date | None
    estimated_delivery: date | None
    status_since: datetime | None
    transit_days: int | None
    events: list[Seen]
    stale_hours: int
    carrier_on_time: tuple[int, int] | None  # (on time, delivered)


@dataclass
class Factor:
    code: str
    points: int
    text: str
    evidence: dict


@dataclass
class Result:
    level: str
    score: int
    confidence: str
    stale: bool
    factors: list[Factor]
    window: tuple[date, date] | None
    basis: dict
    steps: list[Step]


def _count(number: int, unit: str) -> str:
    return f"{number} {unit}{'' if number == 1 else 's'}"


def _words(value: str) -> str:
    return value.replace("_", " ")


def _latest(events: list[Seen], code: str | None = None) -> Seen | None:
    matching = [e for e in events if code is None or e.code == code]
    return max(matching, key=lambda e: e.at, default=None)


def _event_evidence(event: Seen | None) -> dict:
    return {"event_id": str(event.id)} if event else {}


def _overdue(data: Inputs, steps: list[Step]) -> tuple[Factor, int] | None:
    late = [s for s in steps if s.met_at is None and data.today > s.due]
    if not late:
        return None
    worst = min(late, key=lambda s: s.due)
    days = (data.today - worst.due).days
    text = (
        f"{_STEP_NAMES[worst.code]} was due {worst.due.day} {worst.due:%b} "
        f"and has not been reported ({_count(days, 'day')} overdue)"
    )
    evidence = {"step": worst.code, "due": worst.due.isoformat()}
    return Factor("overdue_step", 40, text, evidence), days


def _stale(data: Inputs) -> Factor | None:
    if data.status not in _WITH_CARRIER:
        return None
    # An exception can happen before pickup, when the carrier has nothing to report on.
    if data.status == "exception" and not collected(data.events):
        return None
    last = _latest(data.events)
    if last is None:
        return Factor("stale", 30, "No tracking update has been received", {})
    age = data.now - last.at
    if age <= timedelta(hours=data.stale_hours):
        return None
    hours = int(age.total_seconds() // 3600)
    quiet = _count(hours // 24, "day") if hours >= 48 else _count(hours, "hour")
    return Factor(
        "stale",
        30,
        f"No tracking update for {quiet} (limit {data.stale_hours} hours)",
        _event_evidence(last)
        | {"last_event_at": last.at.isoformat(), "limit_hours": data.stale_hours},
    )


def _problem(data: Inputs) -> Factor | None:
    if data.status not in status.NEEDS_ATTENTION:
        return None
    event = _latest(data.events, status.event_code(data.status))
    return Factor(
        "problem_status",
        40,
        f"The shipment is marked {_words(data.status)}",
        {"status": data.status} | _event_evidence(event),
    )


def _pickup_soon(data: Inputs) -> Factor | None:
    due = data.estimated_delivery
    if data.status not in status.PENDING_PICKUP or due is None:
        return None
    if due > data.today + timedelta(days=PICKUP_SOON_DAYS):
        return None
    return Factor(
        "pickup_soon",
        30,
        f"Not picked up yet, and delivery is estimated for {due.day} {due:%b}",
        {"estimated_delivery": due.isoformat()},
    )


def _long_wait(data: Inputs) -> Factor | None:
    since = data.status_since
    if data.status not in ("at_facility", "customs_hold") or since is None:
        return None
    if data.now - since <= LONG_WAIT:
        return None
    place = "in customs" if data.status == "customs_hold" else "at a facility"
    event = _latest(data.events, status.event_code(data.status))
    return Factor(
        "long_wait",
        20,
        f"Waiting {place} for {_count((data.now - since).days, 'day')}",
        {"since": since.isoformat()} | _event_evidence(event),
    )


def _carrier(data: Inputs) -> Factor | None:
    if data.carrier_on_time is None:
        return None
    on_time, delivered = data.carrier_on_time
    if delivered < MIN_DELIVERIES or on_time / delivered >= POOR_ON_TIME:
        return None
    return Factor(
        "carrier_record",
        10,
        f"This carrier delivered on time {on_time} of {delivered} times "
        f"({round(100 * on_time / delivered)}%) on this project",
        {"on_time": on_time, "delivered": delivered},
    )


def evaluate(data: Inputs) -> Result | None:
    """None for drafts and finished shipments: there is nothing left to warn about."""
    if data.status == "draft" or data.status in status.FINAL:
        return None
    steps = expected(data.planned_pickup, data.transit_days, data.events)
    overdue = _overdue(data, steps)
    stale = _stale(data)
    found = (
        overdue[0] if overdue else None,
        _problem(data),
        stale,
        _pickup_soon(data),
        _long_wait(data),
        _carrier(data),
    )
    factors = [f for f in found if f is not None]
    score = sum(f.points for f in factors)

    known = bool(steps) + (stale is None)
    window = None
    if overdue and data.estimated_delivery:
        end = data.estimated_delivery + timedelta(days=overdue[1])
        # A range that is already over tells nobody anything.
        if end >= data.today:
            window = (max(data.estimated_delivery, data.today), end)
    pickups = [e.at for e in data.events if e.code == "picked_up"]
    start = min(pickups).astimezone(UTC).date() if pickups else data.planned_pickup
    last = _latest(data.events)
    return Result(
        level="high" if score >= HIGH else "medium" if score >= MEDIUM else "low",
        score=score,
        confidence=("low", "medium", "high")[known],
        stale=stale is not None,
        factors=factors,
        window=window,
        basis={
            "transit_days": data.transit_days,
            "start": start.isoformat() if start else None,
            "last_event_at": last.at.isoformat() if last else None,
            "stale_limit_hours": data.stale_hours,
            "has_timeline": bool(steps),
        },
        steps=steps,
    )
