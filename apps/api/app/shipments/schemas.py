from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StringConstraints, model_validator

from app.identity.schemas import Schema
from app.pricing.schemas import PriceOut
from app.risk.schemas import AssessmentOut, RiskOut, StepOut
from app.types import Country, Currency, Mode, Name, Short, Text

Reference = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
Tracking = Annotated[str, StringConstraints(strip_whitespace=True, max_length=64)]
ServiceLevel = Annotated[str, StringConstraints(strip_whitespace=True, max_length=50)]
OptionalCountry = Annotated[str, StringConstraints(to_upper=True, pattern=r"^([A-Za-z]{2})?$")]
Amount = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)]
Measure = Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=3)]
CostKind = Literal["quoted", "estimated", "actual"]


class PartyIn(Schema):
    role: Literal["shipper", "consignee"]
    name: Name
    contact: Text = ""
    email: Text = ""
    phone: Annotated[str, StringConstraints(max_length=50)] = ""


class AddressIn(Schema):
    kind: Literal["pickup", "delivery"]
    line1: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    city: Annotated[str, StringConstraints(max_length=100)] = ""
    region: Annotated[str, StringConstraints(max_length=100)] = ""
    postal_code: Annotated[str, StringConstraints(max_length=20)] = ""
    country: OptionalCountry = ""


class ItemIn(Schema):
    description: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)
    ]
    quantity: int = Field(ge=1, le=1_000_000_000)
    unit_value: Amount | None = None
    currency: Currency | None = None
    country_of_origin: OptionalCountry = ""


class PackageIn(Schema):
    count: int = Field(ge=1, le=100_000)
    weight: Measure
    weight_unit: Literal["kg", "lb"]
    length: Measure | None = None
    width: Measure | None = None
    height: Measure | None = None
    dimension_unit: Literal["cm", "in"] | None = None

    @model_validator(mode="after")
    def _dimensions_need_a_unit(self):
        if (self.length or self.width or self.height) and not self.dimension_unit:
            raise ValueError("dimension_unit is required with dimensions")
        return self


class ShipmentIn(Schema):
    project_id: UUID
    reference: Reference
    tracking_number: Tracking = ""
    mode: Mode
    service_level: ServiceLevel = ""
    carrier_id: UUID | None = None
    carrier_service_id: UUID | None = None
    origin_city: Short
    origin_country: Country
    destination_city: Short
    destination_country: Country
    planned_pickup: date | None = None
    estimated_delivery: date | None = None
    declared_value: Amount | None = None
    declared_currency: Currency | None = None
    parties: list[PartyIn] = Field([], max_length=10)
    addresses: list[AddressIn] = Field([], max_length=10)
    items: list[ItemIn] = Field([], max_length=500)
    packages: list[PackageIn] = Field([], max_length=500)

    @model_validator(mode="after")
    def _value_needs_currency(self):
        if self.declared_value is not None and not self.declared_currency:
            raise ValueError("declared_currency is required with declared_value")
        return self


class ShipmentUpdateIn(Schema):
    version: int
    project_id: UUID | None = None
    reference: Reference | None = None
    tracking_number: Tracking | None = None
    mode: Mode | None = None
    service_level: ServiceLevel | None = None
    carrier_id: UUID | None = None
    carrier_service_id: UUID | None = None
    origin_city: Short | None = None
    origin_country: Country | None = None
    destination_city: Short | None = None
    destination_country: Country | None = None
    planned_pickup: date | None = None
    estimated_delivery: date | None = None
    declared_value: Amount | None = None
    declared_currency: Currency | None = None
    parties: list[PartyIn] | None = Field(None, max_length=10)
    addresses: list[AddressIn] | None = Field(None, max_length=10)
    items: list[ItemIn] | None = Field(None, max_length=500)
    packages: list[PackageIn] | None = Field(None, max_length=500)

    @model_validator(mode="after")
    def _required_fields_cannot_be_cleared(self):
        clearable = {
            "carrier_id",
            "carrier_service_id",
            "planned_pickup",
            "estimated_delivery",
            "declared_value",
            "declared_currency",
        }
        for name in self.model_fields_set - clearable:
            if getattr(self, name) is None:
                raise ValueError(f"{name} cannot be empty")
        return self


class StatusChangeIn(Schema):
    to: str
    version: int
    description: Annotated[str, StringConstraints(max_length=500)] = ""
    city: Annotated[str, StringConstraints(max_length=100)] = ""
    country: OptionalCountry = ""


class NoteIn(Schema):
    body: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class CostIn(Schema):
    kind: CostKind
    amount: Amount
    currency: Currency


class CostsIn(Schema):
    version: int  # of the shipment: the list replaces every cost, so it must be current
    costs: list[CostIn] = Field(max_length=30)

    @model_validator(mode="after")
    def _one_per_kind_and_currency(self):
        keys = [(c.kind, c.currency) for c in self.costs]
        if len(keys) != len(set(keys)):
            raise ValueError("Give one amount per cost kind and currency")
        return self


class ShipmentOut(Schema):
    id: UUID
    reference: str
    tracking_number: str
    project_id: UUID
    project_name: str
    mode: str
    service_level: str
    status: str
    carrier_id: UUID | None
    carrier_name: str | None
    origin_city: str
    origin_country: str
    destination_city: str
    destination_country: str
    planned_pickup: date | None
    estimated_delivery: date | None
    actual_delivery: date | None
    data_origin: str
    created_at: datetime
    version: int
    is_delayed: bool
    is_at_risk: bool
    risk_level: str | None
    risk_stale: bool


class NoteOut(Schema):
    id: UUID
    author_name: str | None
    body: str
    created_at: datetime


class EstimateOut(Schema):
    estimated_delivery: date
    source: str
    set_at: datetime


class EventOut(Schema):
    id: UUID
    event_time: datetime
    received_at: datetime
    code: str
    description: str
    city: str
    country: str
    source: str
    applied: bool


class HistoryOut(Schema):
    from_status: str | None
    to_status: str
    changed_at: datetime
    source: str


class ShipmentDetail(ShipmentOut):
    carrier_service_id: UUID | None
    carrier_service_name: str | None
    declared_value: Decimal | None
    declared_currency: str | None
    parties: list[PartyIn]
    addresses: list[AddressIn]
    items: list[ItemIn]
    packages: list[PackageIn]
    notes: list[NoteOut]
    costs: list[CostIn]
    estimates: list[EstimateOut]
    events: list[EventOut]
    history: list[HistoryOut]
    allowed_transitions: list[str]
    risk: RiskOut | None
    timeline: list[StepOut]
    assessments: list[AssessmentOut]
    price: PriceOut | None  # the expected price from a rate card
    price_history: list[PriceOut]
    price_missing: str | None  # no_service | no_packages | no_rate_card
    warnings: list[str] = []
