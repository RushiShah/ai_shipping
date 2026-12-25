from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import StringConstraints

from app.documents.schemas import ChangeOut, VersionIn
from app.identity.schemas import Schema


class InvoiceRow(Schema):
    id: UUID
    filename: str
    invoice_number: str | None
    carrier_name: str | None
    total: Decimal | None
    currency: str | None
    status: str
    flag_count: int
    uploaded_at: datetime


class ShipmentInvoiceOut(Schema):
    id: UUID
    invoice_number: str
    status: str
    amount: Decimal  # what this invoice bills this shipment
    currency: str


class InvoiceUploadOut(Schema):
    id: UUID
    duplicate: bool  # the same file is already among the freight invoices


class CarrierRef(Schema):
    id: UUID
    name: str


class ShipmentRef(Schema):
    id: UUID
    reference: str


class LineOut(Schema):
    row: str
    name: str
    kind: str
    amount: Decimal


class SectionOut(Schema):
    row: str
    tracking_number: str | None
    reference: str | None
    shipment: ShipmentRef | None
    billed: Decimal  # this section's charges
    # On a shipment's first section only: the agreed total, and everything billed against it.
    expected: Decimal | None
    difference: Decimal | None
    lines: list[LineOut]


class FlagOut(Schema):
    id: UUID
    kind: str
    section_row: str | None
    line_row: str | None
    billed: Decimal | None
    expected: Decimal | None
    message: str
    judgement: str | None
    note: str | None
    judged_by: str | None


class ConfirmIn(VersionIn):
    carrier_id: UUID | None = None  # for a name the system does not recognise


class ReviewIn(Schema):
    review_version: int


class MatchIn(ReviewIn):
    shipment_id: UUID | None  # None: bill no shipment


Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]


class JudgeIn(ReviewIn):
    judgement: Literal["valid", "invalid", "needs_info"]
    note: Note | None = None


class RecommendIn(ReviewIn):
    action: Literal["approve", "dispute"]
    note: Note | None = None


class ReturnIn(ReviewIn):
    note: Annotated[Note, StringConstraints(min_length=1)]


class ActionOut(Schema):
    action: str
    by: str | None
    note: str | None
    at: datetime


class InvoiceDetail(Schema):
    id: UUID
    filename: str
    content_type: str
    status: str  # the file's state until confirmed, then the invoice's
    error: str | None
    uploaded_at: datetime
    version: int  # of the read values: edit, confirm, retry
    review_version: int | None  # of the invoice: match, recheck, judge, decide
    data: dict[str, Any] | None
    confidence: dict[str, float]
    pages: dict[str, int]
    checked: list[str]
    missing: list[str]
    unchecked: list[str]
    changes: list[ChangeOut]
    simulated: bool = True  # no real extraction service is connected
    # From here on: empty until the invoice has been confirmed.
    carrier: CarrierRef | None = None
    invoice_number: str | None = None
    currency: str | None = None
    tax: Decimal | None = None
    total: Decimal | None = None
    sections: list[SectionOut] = []
    loose: list[LineOut] = []
    flags: list[FlagOut] = []
    recommendation: str | None = None
    recommendation_note: str | None = None
    recommended_by: str | None = None
    returned_note: str | None = None
    decided_by: str | None = None
    decided_at: datetime | None = None
    actions: list[ActionOut] = []
    can_decide: bool = False  # recommended, and the caller may be the second person
    dispute_summary: str | None = None
