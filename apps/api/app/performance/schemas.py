from datetime import date
from decimal import Decimal
from uuid import UUID

from app.identity.schemas import Schema


class Figure(Schema):
    value: float | None  # None: fewer than ten shipments
    count: int
    previous: float | None


class AverageCost(Schema):
    currency: str
    value: Decimal | None
    count: int


class GroupFigures(Schema):
    carrier_id: UUID
    carrier_name: str
    carrier_service_id: UUID | None
    service_name: str | None
    shipments: int
    on_time: Figure
    transit_days: Figure
    delay_rate: Figure
    exception_rate: Figure
    average_cost: list[AverageCost]


class Underperforming(Schema):
    carrier_id: UUID
    carrier_name: str
    origin_country: str
    destination_country: str
    mode: str
    on_time: float
    route_on_time: float
    count: int


class PerformanceOut(Schema):
    start: date
    end: date
    previous_start: date
    previous_end: date
    groups: list[GroupFigures]
    underperforming: list[Underperforming]
