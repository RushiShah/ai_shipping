"""All figures come from the same filtered shipment query the list uses, so they reconcile."""

from datetime import date

from sqlalchemy import Select, and_, func, select

from app.carriers.models import Carrier
from app.dashboard.schemas import (
    CarrierSummary,
    Cost,
    Counts,
    Dashboard,
    Location,
    Month,
    OnTime,
    RecentEvent,
)
from app.demo.data import locate
from app.identity.deps import Context
from app.shipments import repository as repo
from app.shipments import status
from app.shipments.models import Shipment, ShipmentCost
from app.tracking.models import ShipmentEvent

MAX_LOCATIONS = 500
RECENT_EVENTS = 15

_due = func.coalesce(Shipment.estimate_at_pickup, Shipment.estimated_delivery)
_delivered = Shipment.status == "delivered"
# A delivery with no estimate to compare against is not counted as on time or late.
_measurable = and_(_delivered, _due.is_not(None))
_on_time = and_(_measurable, Shipment.actual_delivery <= _due)


def _rate(on_time: int, delivered: int) -> float | None:
    return round(on_time / delivered, 4) if delivered else None


def build(context: Context, filters: repo.ShipmentFilters) -> Dashboard:
    on = repo.today()
    base = repo.apply_filters(repo.visible(context), filters, on)
    return Dashboard(
        counts=_counts(context, base, on),
        on_time=_on_time_total(context, base),
        monthly=_monthly(context, base),
        costs=_costs(context, base),
        carriers=_carriers(context, base, on),
        recent_events=_recent_events(context, base),
        locations=_locations(context, base),
    )


def _counts(context: Context, base: Select, on: date) -> Counts:
    by_status = dict(
        context.db.execute(
            base.with_only_columns(Shipment.status, func.count()).group_by(Shipment.status)
        ).all()
    )

    def of(statuses) -> int:
        return sum(by_status.get(s, 0) for s in statuses)

    delayed, at_risk = context.db.execute(
        base.with_only_columns(
            func.count().filter(repo.delayed(on)), func.count().filter(repo.at_risk(on))
        )
    ).one()
    return Counts(
        total=sum(by_status.values()),
        by_status=by_status,
        in_transit=of(status.IN_TRANSIT),
        delivered=of(("delivered",)),
        pending_pickup=of(status.PENDING_PICKUP),
        delayed=delayed,
        at_risk=at_risk,
        exception=of(status.EXCEPTION),
    )


def _on_time_total(context: Context, base: Select) -> OnTime:
    on_time, delivered = context.db.execute(
        base.with_only_columns(func.count().filter(_on_time), func.count().filter(_measurable))
    ).one()
    return OnTime(rate=_rate(on_time, delivered), on_time=on_time, delivered=delivered)


def _month_of(column):
    return func.to_char(column, "YYYY-MM")


def _created_month():
    return _month_of(func.timezone("UTC", Shipment.created_at))


def _monthly(context: Context, base: Select) -> list[Month]:
    """Shipments by month created; deliveries by month delivered."""
    months: dict[str, dict[str, int]] = {}
    empty = {"shipments": 0, "delivered": 0, "on_time": 0}
    created = _created_month().label("month")
    for month, count in context.db.execute(
        base.with_only_columns(created, func.count()).group_by(created)
    ):
        months.setdefault(month, dict(empty))["shipments"] = count
    delivered = _month_of(Shipment.actual_delivery).label("month")
    for month, count, on_time in context.db.execute(
        base.with_only_columns(delivered, func.count(), func.count().filter(_on_time))
        .where(_measurable)
        .group_by(delivered)
    ):
        entry = months.setdefault(month, dict(empty))
        entry["delivered"], entry["on_time"] = count, on_time
    return [Month(month=m, **months[m]) for m in sorted(months)]


def _costs(context: Context, base: Select) -> list[Cost]:
    month = _created_month().label("month")
    rows = context.db.execute(
        base.with_only_columns(month, ShipmentCost.currency, func.sum(ShipmentCost.amount))
        .join(ShipmentCost, ShipmentCost.shipment_id == Shipment.id)
        .where(ShipmentCost.kind == "actual")
        .group_by(month, ShipmentCost.currency)
        .order_by(month, ShipmentCost.currency)
    )
    return [Cost(month=m, currency=c, amount=a) for m, c, a in rows]


def _carriers(context: Context, base: Select, on: date) -> list[CarrierSummary]:
    rows = context.db.execute(
        base.with_only_columns(
            Carrier.id,
            Carrier.name,
            func.count(),
            func.count().filter(_measurable),
            func.count().filter(_on_time),
            func.count().filter(repo.delayed(on)),
        )
        .outerjoin(Carrier, Carrier.id == Shipment.carrier_id)
        .group_by(Carrier.id, Carrier.name)
        .order_by(func.count().desc(), Carrier.name)
    )
    return [
        CarrierSummary(
            carrier_id=i,
            name=n or "No carrier",
            shipments=total,
            delivered=delivered,
            on_time_rate=_rate(on_time, delivered),
            delayed=delayed,
        )
        for i, n, total, delivered, on_time, delayed in rows
    ]


def _recent_events(context: Context, base: Select) -> list[RecentEvent]:
    rows = context.db.execute(
        base.with_only_columns(
            Shipment.id,
            Shipment.reference,
            ShipmentEvent.event_time,
            ShipmentEvent.description,
            ShipmentEvent.source,
        )
        .join(ShipmentEvent, ShipmentEvent.shipment_id == Shipment.id)
        .order_by(ShipmentEvent.event_time.desc(), Shipment.reference)
        .limit(RECENT_EVENTS)
    )
    return [
        RecentEvent(shipment_id=i, reference=r, event_time=t, description=d, source=s)
        for i, r, t, d, s in rows
    ]


def _locations(context: Context, base: Select) -> list[Location]:
    """Where unfinished shipments were last reported, or their origin."""
    latest_city = (
        select(ShipmentEvent.city + "|" + ShipmentEvent.country)
        .where(ShipmentEvent.shipment_id == Shipment.id, ShipmentEvent.city != "")
        .order_by(ShipmentEvent.event_time.desc())
        .limit(1)
        .correlate(Shipment)
        .scalar_subquery()
    )
    rows = context.db.execute(
        base.with_only_columns(
            Shipment.id,
            Shipment.reference,
            Shipment.status,
            Shipment.origin_city,
            Shipment.origin_country,
            latest_city,
        )
        .where(Shipment.status.not_in(sorted(status.FINAL)))
        .order_by(Shipment.reference)
        .limit(MAX_LOCATIONS)
    )
    result = []
    for shipment_id, reference, state, city, country, latest in rows:
        if latest:
            city, country = latest.rsplit("|", 1)
        point = locate(city, country)
        if point:
            result.append(
                Location(
                    shipment_id=shipment_id,
                    reference=reference,
                    status=state,
                    city=city,
                    lat=point[0],
                    lng=point[1],
                )
            )
    return result
