from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import Field, StringConstraints

from app.identity.schemas import Schema
from app.shipments.schemas import AddressIn, ItemIn, PackageIn, PartyIn, ShipmentIn

DocType = Literal["commercial_invoice", "packing_list"]


class DocumentSummary(Schema):
    id: UUID
    set_id: UUID
    project_id: UUID
    filename: str
    content_type: str
    size_bytes: int
    status: str
    doc_type: str | None
    error: str | None
    uploaded_at: datetime
    version: int


class ChangeOut(Schema):
    path: str
    old: str | None
    new: str | None
    by: str | None
    at: datetime


class DocumentDetail(DocumentSummary):
    data: dict[str, Any] | None
    confidence: dict[str, float]
    pages: dict[str, int]
    checked: list[str]
    missing: list[str]
    unchecked: list[str]
    changes: list[ChangeOut]
    simulated: bool = True  # no real extraction service is connected


class VersionIn(Schema):
    version: int


class EditIn(VersionIn):
    data: dict[str, Any]
    checked: list[Annotated[str, StringConstraints(max_length=100)]] = Field([], max_length=5000)


class TypeIn(VersionIn):
    doc_type: DocType


class MoveIn(VersionIn):
    set_id: UUID | None


class UploadOut(Schema):
    document: DocumentSummary
    set_id: UUID
    duplicate: bool  # the same file is already in this project


class DifferenceOut(Schema):
    check: str
    field: str
    left_label: str
    left_value: str
    right_label: str
    right_value: str
    reason: str


class ShipmentRef(Schema):
    id: UUID
    reference: str


class SetOut(Schema):
    id: UUID
    project_id: UUID
    shipment: ShipmentRef | None
    link_kind: str | None
    documents: list[DocumentSummary]
    differences: list[DifferenceOut]
    missing_types: list[DocType]
    blocked: str | None  # why a shipment cannot be created from this set
    notes: list[str]  # comparisons that could not be made


class ShipmentDraft(Schema):
    """What the documents say, to pre-fill a new shipment. The user can change any of it."""

    project_id: UUID
    origin_city: str | None
    origin_country: str | None
    destination_city: str | None
    destination_country: str | None
    declared_value: str | None
    declared_currency: str | None
    parties: list[PartyIn]
    addresses: list[AddressIn]
    items: list[ItemIn]
    packages: list[PackageIn]
    differences: list[DifferenceOut]
    versions: dict[UUID, int]  # the documents this was built from


class ShipmentFromSetIn(Schema):
    shipment: ShipmentIn
    acknowledged_differences: bool = False
    versions: dict[UUID, int] = Field(max_length=100)


class LinkIn(Schema):
    shipment_id: UUID
