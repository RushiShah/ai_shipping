"""Carrier figures, each over a population that can be listed shipment by shipment."""

from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from uuid import UUID

from sqlalchemy import Date, Select, cast, exists, func, select

from app.carriers.models import Carrier, CarrierService
from app.errors import AppError
from app.identity.deps import Context
from app.performance.schemas import AverageCost, Figure, GroupFigures, Underperforming
from app.shipments import repository as repo
from app.shipments import status
from app.shipments.models import Shipment, ShipmentCost, StatusHistory

ENOUGH = 10  # a figure resting on fewer shipments has no value
GAP = Fraction(1, 10)  # how far below the route's on-time rate counts as underperforming
METRICS = ("on_time", "transit_days", "delay_rate", "exception_rate", "average_cost")


@dataclass(frozen=True)
class Filters:
    origin_country: str | None = None
    destination_country: str | None = None
    mode: str | None = None
    carrier_id: UUID | None = None
    carrier_service_id: UUID | None = None
    start: date | None = None  # pickup date; the last 365 days by default
    end: date | None = None

    def period(self) -> tuple[date, date]:
        end = self.end or repo.today()
        start = self.start or end - timedelta(days=364)
        if not (1900 <= start.year and end.year <= 2200):
            raise AppError(422, "invalid_period", "Choose dates between 1900 and 2200")
        if start > end:
            raise AppError(422, "invalid_period", "The start date is after the end date")
        return start, end

    def previous(self) -> "Filters":
        """The same length of time ending the day before."""
        start, end = self.period()
        before = start - timedelta(days=1)
        return replace(self, start=before - (end - start), end=before)


def _picked_up(context: Context):
    return (
        select(StatusHistory.shipment_id, func.min(StatusHistory.changed_at).label("at"))
        .where(
            StatusHistory.organization_id == context.org_id,
            StatusHistory.to_status == "picked_up",
        )
        .group_by(StatusHistory.shipment_id)
        .subquery()
    )


def _ever(*statuses: str):
    return exists(
        select(StatusHistory.id).where(
            StatusHistory.shipment_id == Shipment.id, StatusHistory.to_status.in_(statuses)
        )
    ).correlate(Shipment)


def _late():
    return repo.MEASURABLE & ~repo.ON_TIME


def _population(context: Context, filters: Filters) -> tuple[Select, object]:
    """Visible shipments with a carrier, picked up in the period. Returns the pickup date too."""
    start, end = filters.period()
    picked = _picked_up(context)
    pickup = cast(func.timezone("UTC", picked.c.at), Date)
    conditions = [Shipment.carrier_id.is_not(None), pickup >= start, pickup <= end]
    for column, value in (
        (Shipment.origin_country, filters.origin_country),
        (Shipment.destination_country, filters.destination_country),
        (Shipment.mode, filters.mode),
        (Shipment.carrier_id, filters.carrier_id),
        (Shipment.carrier_service_id, filters.carrier_service_id),
    ):
        if value:
            conditions.append(column == value)
    statement = repo.visible(context).join(picked, picked.c.shipment_id == Shipment.id)
    return statement.where(*conditions), pickup


def shipments_query(
    context: Context, filters: Filters, metric: str, currency: str | None = None
) -> Select:
    """Exactly the shipments a figure rests on."""
    statement, _ = _population(context, filters)
    if metric == "on_time":
        statement = statement.where(repo.MEASURABLE)
    elif metric == "transit_days":
        statement = statement.where(
            Shipment.status == "delivered", Shipment.actual_delivery.is_not(None)
        )
    elif metric == "average_cost":
        costed = select(ShipmentCost.shipment_id).where(ShipmentCost.kind == "actual")
        if currency:
            costed = costed.where(ShipmentCost.currency == currency)
        statement = statement.where(Shipment.id.in_(costed))
    return statement


def _share(part: int, whole: int) -> float | None:
    return round(part / whole, 4) if whole >= ENOUGH else None


def _numbers(context: Context, filters: Filters, keys: list) -> dict[tuple, dict]:
    statement, pickup = _population(context, filters)
    delivered = (Shipment.status == "delivered") & Shipment.actual_delivery.is_not(None)
    rows = context.db.execute(
        statement.with_only_columns(
            *keys,
            func.count().label("shipments"),
            func.count().filter(repo.MEASURABLE).label("measurable"),
            func.count().filter(repo.ON_TIME).label("on_time"),
            func.count().filter(delivered).label("delivered"),
            func.sum(Shipment.actual_delivery - pickup).filter(delivered).label("days"),
            func.count().filter(_ever("delayed") | _late()).label("delayed"),
            func.count().filter(_ever(*status.EXCEPTION)).label("exceptions"),
        ).group_by(*keys)
    ).mappings()
    return {tuple(row[k.key] for k in keys): dict(row) for row in rows}


def _values(row: dict) -> dict[str, tuple[float | None, int]]:
    delivered, total = row["delivered"], row["shipments"]
    transit = round(float(row["days"]) / delivered, 1) if delivered >= ENOUGH else None
    return {
        "on_time": (_share(row["on_time"], row["measurable"]), row["measurable"]),
        "transit_days": (transit, delivered),
        "delay_rate": (_share(row["delayed"], total), total),
        "exception_rate": (_share(row["exceptions"], total), total),
    }


def _costs(context: Context, filters: Filters, keys: list) -> dict[tuple, list[AverageCost]]:
    statement, _ = _population(context, filters)
    rows = context.db.execute(
        statement.join(ShipmentCost, ShipmentCost.shipment_id == Shipment.id)
        .where(ShipmentCost.kind == "actual")
        .with_only_columns(
            *keys, ShipmentCost.currency, func.sum(ShipmentCost.amount), func.count()
        )
        .group_by(*keys, ShipmentCost.currency)
        .order_by(ShipmentCost.currency)
    )
    found: dict[tuple, list[AverageCost]] = {}
    for *key, currency, total, count in rows:
        mean = (total / count).quantize(Decimal("0.01"), ROUND_HALF_UP) if count >= ENOUGH else None
        found.setdefault(tuple(key), []).append(
            AverageCost(currency=currency, value=mean, count=count)
        )
    return found


def figures(context: Context, filters: Filters, group: str) -> list[GroupFigures]:
    keys = [Shipment.carrier_id]
    if group == "service":
        keys.append(Shipment.carrier_service_id)
    now = _numbers(context, filters, keys)
    before = _numbers(context, filters.previous(), keys)
    costs = _costs(context, filters, keys)
    carriers = dict(
        context.db.execute(
            select(Carrier.id, Carrier.name).where(Carrier.organization_id == context.org_id)
        ).all()
    )
    services = dict(
        context.db.execute(
            select(CarrierService.id, CarrierService.name).where(
                CarrierService.organization_id == context.org_id
            )
        ).all()
    )

    found = []
    for key, row in now.items():
        service_id = key[1] if group == "service" else None
        if group == "service" and service_id is None:
            continue  # a carrier named without a service belongs to no service row
        earlier = _values(before[key]) if key in before else {}
        found.append(
            GroupFigures(
                carrier_id=key[0],
                carrier_name=carriers[key[0]],
                carrier_service_id=service_id,
                service_name=services.get(service_id) if service_id else None,
                shipments=row["shipments"],
                average_cost=costs.get(key, []),
                **{
                    name: Figure(value=value, count=count, previous=earlier.get(name, (None,))[0])
                    for name, (value, count) in _values(row).items()
                },
            )
        )
    return sorted(found, key=lambda g: (g.carrier_name, g.service_name or ""))


def underperforming(context: Context, filters: Filters) -> list[Underperforming]:
    """Carriers well below everyone together on the same route and mode."""
    keys = [
        Shipment.carrier_id,
        Shipment.origin_country,
        Shipment.destination_country,
        Shipment.mode,
    ]
    everyone = replace(filters, carrier_id=None, carrier_service_id=None)
    rows = _numbers(context, everyone, keys)
    routes: dict[tuple, list[int]] = {}
    for key, row in rows.items():
        total = routes.setdefault(key[1:], [0, 0])
        total[0] += row["on_time"]
        total[1] += row["measurable"]

    names = dict(
        context.db.execute(
            select(Carrier.id, Carrier.name).where(Carrier.organization_id == context.org_id)
        ).all()
    )
    found = []
    for (carrier_id, *route), row in rows.items():
        on_time, count = row["on_time"], row["measurable"]
        route_on_time, route_count = routes[tuple(route)]
        if filters.carrier_id and carrier_id != filters.carrier_id:
            continue
        if count < ENOUGH or route_count < ENOUGH:
            continue
        if Fraction(route_on_time, route_count) - Fraction(on_time, count) < GAP:
            continue
        origin, destination, mode = route
        found.append(
            Underperforming(
                carrier_id=carrier_id,
                carrier_name=names[carrier_id],
                origin_country=origin,
                destination_country=destination,
                mode=mode,
                on_time=round(on_time / count, 4),
                route_on_time=round(route_on_time / route_count, 4),
                count=count,
            )
        )
    return sorted(found, key=lambda u: (u.on_time - u.route_on_time, u.carrier_name))
