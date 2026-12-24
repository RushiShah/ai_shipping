from datetime import date
from decimal import Decimal
from uuid import UUID

from pydantic import Field, model_validator

from app.identity.schemas import Schema
from app.performance.ranking import Priority
from app.pricing.schemas import PriceLine
from app.shipments.schemas import PackageIn
from app.types import Country, Mode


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


class CompareIn(Schema):
    """A shipment, or the route and goods typed in."""

    shipment_id: UUID | None = None
    origin_country: Country | None = None
    destination_country: Country | None = None
    mode: Mode | None = None
    packages: list[PackageIn] | None = Field(None, max_length=500)
    pickup_date: date | None = None
    arrive_by: date | None = None
    priority: Priority | None = None

    @model_validator(mode="after")
    def _one_way_of_asking(self):
        typed = (self.origin_country, self.destination_country, self.mode, self.packages)
        if self.shipment_id:
            if any(typed) or self.pickup_date:
                raise ValueError("Give a shipment or the details, not both")
        elif not all(typed):
            raise ValueError("Give the origin, destination, mode and at least one package")
        for day in (self.pickup_date, self.arrive_by):
            if day and not 1900 <= day.year <= 2200:
                raise ValueError("Choose a date between 1900 and 2200")
        return self


class CompareOption(Schema):
    service_id: UUID
    carrier_id: UUID
    carrier_name: str
    service_name: str
    total: Decimal | None
    currency: str | None
    lines: list[PriceLine]
    chargeable_kg: Decimal | None
    transit_days: int
    on_time: float | None
    on_time_count: int
    meets_date: bool | None
    has_rate: bool
    is_demo: bool


class CompareOut(Schema):
    priority: Priority
    origin_country: str
    destination_country: str
    mode: str
    pickup_date: date
    options: list[CompareOption]
    suggested: UUID | None
    explanation: list[str]
    demo_rates: bool
