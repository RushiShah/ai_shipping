from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StringConstraints

from app.identity.schemas import Schema

ReviewStatus = Literal["cleared", "needs_attention", "blocked"]


class ReviewIn(Schema):
    status: ReviewStatus
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""
    version: int  # of the shipment that was looked at
    findings_id: str = Field(max_length=64)  # of the findings that were looked at


class ReviewOut(Schema):
    status: ReviewStatus
    note: str
    reviewed_by: str | None
    reviewed_at: datetime
    rules_version: str
    stale: bool


class FindingOut(Schema):
    code: str
    severity: Literal["problem", "warning", "info"]
    message: str
    document_id: UUID | None


class SuggestionOut(Schema):
    item: str
    code: str
    description: str


class ComplianceOut(Schema):
    shipment_id: UUID
    reference: str
    version: int
    international: bool
    findings: list[FindingOut]
    findings_id: str
    hs_suggestions: list[SuggestionOut]
    rules_version: str
    disclaimer: str
    review: ReviewOut | None


class ComplianceRow(Schema):
    shipment_id: UUID
    reference: str
    mode: str
    origin_country: str
    destination_country: str
    status: str
    problems: int
    review: ReviewOut | None
