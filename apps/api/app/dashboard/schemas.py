from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel


class Counts(BaseModel):
    total: int
    by_status: dict[str, int]
    in_transit: int
    delivered: int
    pending_pickup: int
    delayed: int
    at_risk: int
    stale: int
    exception: int


class OnTime(BaseModel):
    rate: float | None
    on_time: int
    delivered: int


class Month(BaseModel):
    month: str
    shipments: int
    delivered: int
    on_time: int


class Cost(BaseModel):
    month: str
    currency: str
    amount: Decimal


class CarrierSummary(BaseModel):
    carrier_id: UUID | None
    name: str
    shipments: int
    delivered: int
    on_time_rate: float | None
    delayed: int


class RecentEvent(BaseModel):
    shipment_id: UUID
    reference: str
    event_time: datetime
    description: str
    source: str


class Location(BaseModel):
    shipment_id: UUID
    reference: str
    status: str
    city: str
    lat: float
    lng: float


class Dashboard(BaseModel):
    counts: Counts
    on_time: OnTime
    monthly: list[Month]
    costs: list[Cost]
    carriers: list[CarrierSummary]
    recent_events: list[RecentEvent]
    locations: list[Location]
