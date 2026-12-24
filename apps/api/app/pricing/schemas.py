from datetime import date
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StringConstraints, field_validator, model_validator

from app.identity.schemas import Schema
from app.pricing import rules
from app.types import Country, Currency

Amount = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
Rate = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=4)]
Weight = Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=3)]


class Band(Schema):
    up_to_kg: Weight | None = None
    per_kg: Rate


class Surcharge(Schema):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
    kind: Literal["percent", "fixed"]
    value: Rate
    always: bool = True


class RateCardIn(Schema):
    carrier_service_id: UUID
    origin_country: Country
    destination_country: Country
    currency: Currency
    valid_from: date
    valid_to: date
    minimum_charge: Amount
    divisor: int | None = Field(default=None, ge=1, le=100_000)
    bands: list[Band] = Field(min_length=1, max_length=20)
    surcharges: list[Surcharge] = Field(default=[], max_length=20)

    @field_validator("bands")
    @classmethod
    def bands_rise(cls, bands: list[Band]) -> list[Band]:
        rules.check_bands([rules.Band(b.up_to_kg, b.per_kg) for b in bands])
        return bands

    @model_validator(mode="after")
    def period_is_forwards(self) -> "RateCardIn":
        if self.valid_to < self.valid_from:
            raise ValueError("The end date is before the start date")
        return self


class RateCardEndIn(Schema):
    valid_to: date


class RateCardOut(Schema):
    id: UUID
    carrier_id: UUID
    carrier_service_id: UUID
    service_name: str
    origin_country: str
    destination_country: str
    currency: str
    valid_from: date
    valid_to: date
    minimum_charge: Decimal
    divisor: int
    bands: list[Band]
    surcharges: list[Surcharge]
    used: bool
    last_priced_on: date | None
    is_demo: bool
