"""Every shipment query starts from `visible`, so scope cannot be forgotten in one place."""

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from uuid import UUID

from sqlalchemy import ColumnElement, Select, and_, func, not_, or_, select

from app.identity.deps import Context
from app.shipments import status
from app.shipments.models import Shipment


@dataclass
class ShipmentFilters:
    created_from: date | None = None
    created_to: date | None = None
    project_id: UUID | None = None
    origin: str | None = None
    destination: str | None = None
    carrier_id: UUID | None = None
    status: list[str] = field(default_factory=list)
    mode: str | None = None
    q: str | None = None
    flag: str | None = None


def today() -> date:
    return datetime.now(UTC).date()


def visible(context: Context) -> Select:
    statement = select(Shipment).where(
        Shipment.organization_id == context.org_id, Shipment.deleted_at.is_(None)
    )
    if context.project_ids is not None:
        statement = statement.where(Shipment.project_id.in_(context.project_ids))
    return statement


_due = func.coalesce(Shipment.estimate_at_pickup, Shipment.estimated_delivery)
# A delivery with no estimate to compare against is not counted as on time or late.
MEASURABLE = and_(Shipment.status == "delivered", _due.is_not(None))
ON_TIME = and_(MEASURABLE, Shipment.actual_delivery <= _due)


def delayed(on: date) -> ColumnElement[bool]:
    return or_(
        Shipment.status == "delayed",
        and_(
            Shipment.estimated_delivery.is_not(None),
            Shipment.estimated_delivery < on,
            Shipment.status.not_in(sorted(status.FINAL)),
        ),
    )


def at_risk(on: date) -> ColumnElement[bool]:
    """A transparent rule until predictive scoring exists."""
    return and_(
        not_(delayed(on)),
        or_(
            Shipment.status.in_(status.NEEDS_ATTENTION),
            and_(
                Shipment.estimated_delivery.is_not(None),
                Shipment.estimated_delivery <= on + timedelta(days=2),
                Shipment.status.in_(status.PENDING_PICKUP),
            ),
        ),
    )


def flag_condition(flag: str, on: date) -> ColumnElement[bool]:
    conditions = {
        "delayed": delayed(on),
        "at_risk": at_risk(on),
        "in_transit": Shipment.status.in_(status.IN_TRANSIT),
        "pending_pickup": Shipment.status.in_(status.PENDING_PICKUP),
        "exception": Shipment.status.in_(status.EXCEPTION),
    }
    return conditions[flag]


def _place(city, country, value: str) -> ColumnElement[bool]:
    return or_(city.icontains(value, autoescape=True), country == value.upper())


def apply_filters(statement: Select, filters: ShipmentFilters, on: date) -> Select:
    f = filters
    conditions: list[ColumnElement[bool]] = []
    if f.created_from:
        start = datetime.combine(f.created_from, time.min, UTC)
        conditions.append(Shipment.created_at >= start)
    if f.created_to:
        end = datetime.combine(f.created_to + timedelta(days=1), time.min, UTC)
        conditions.append(Shipment.created_at < end)
    if f.project_id:
        conditions.append(Shipment.project_id == f.project_id)
    if f.origin:
        conditions.append(_place(Shipment.origin_city, Shipment.origin_country, f.origin))
    if f.destination:
        conditions.append(
            _place(Shipment.destination_city, Shipment.destination_country, f.destination)
        )
    if f.carrier_id:
        conditions.append(Shipment.carrier_id == f.carrier_id)
    if f.status:
        conditions.append(Shipment.status.in_(f.status))
    if f.mode:
        conditions.append(Shipment.mode == f.mode)
    if f.q:
        conditions.append(
            or_(
                Shipment.reference.icontains(f.q, autoescape=True),
                Shipment.tracking_number.icontains(f.q, autoescape=True),
            )
        )
    if f.flag:
        conditions.append(flag_condition(f.flag, on))
    return statement.where(*conditions)
