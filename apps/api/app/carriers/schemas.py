from typing import Annotated
from uuid import UUID

from pydantic import Field, StringConstraints

from app.identity.schemas import Schema
from app.types import Mode, Name, Short, Text

Code = Annotated[
    str,
    StringConstraints(strip_whitespace=True, to_upper=True, pattern=r"^[A-Za-z0-9_-]{1,20}$"),
]
Modes = Annotated[list[Mode], Field(min_length=1, max_length=4)]


class ServiceIn(Schema):
    name: Short
    mode: Mode
    service_level: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)
    ]
    transit_days: int = Field(ge=0, le=180)


class ServiceOut(Schema):
    id: UUID
    name: str
    mode: str
    service_level: str
    transit_days: int
    is_active: bool


class ServiceUpdateIn(Schema):
    is_active: bool


class CarrierIn(Schema):
    name: Name
    code: Code
    modes: Modes
    service_regions: Annotated[str, StringConstraints(max_length=500)] = ""
    contact_name: Text = ""
    contact_email: Text = ""


class CarrierUpdateIn(Schema):
    name: Name | None = None
    modes: Modes | None = None
    service_regions: Annotated[str, StringConstraints(max_length=500)] | None = None
    contact_name: Text | None = None
    contact_email: Text | None = None
    is_active: bool | None = None


class CarrierOut(Schema):
    id: UUID
    name: str
    code: str
    modes: list[str]
    service_regions: str
    contact_name: str
    contact_email: str
    is_active: bool
    services: list[ServiceOut] = []
