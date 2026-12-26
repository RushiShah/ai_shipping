from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, StringConstraints

from app.assistant.schemas import StatementOut
from app.identity.schemas import Schema

Category = Literal[
    "delivery_delay", "missed_pickup", "no_movement", "customs_hold", "missing_document",
    "document_mismatch", "address_issue", "failed_delivery", "damaged", "lost",
    "unexpected_charge", "carrier_failure", "other",
]  # fmt: skip
Severity = Literal["low", "medium", "high", "critical"]
CaseStatus = Literal["open", "in_progress", "escalated", "resolved", "dismissed"]

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]
Comment = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class CaseIn(Schema):
    category: Category
    title: Title
    detail: Text = ""
    severity: Severity = "medium"
    shipment_id: UUID | None = None


class CaseUpdateIn(Schema):
    version: int
    severity: Severity | None = None
    status: CaseStatus | None = None
    owner_id: UUID | None = None
    due_at: AwareDatetime | None = None
    resolution: Text | None = None


class CommentIn(Schema):
    text: Comment


class Ref(Schema):
    id: UUID
    reference: str


class CaseOut(Schema):
    id: UUID
    category: str
    severity: str
    status: str
    title: str
    owner_name: str | None
    due_at: datetime
    overdue: bool
    source: str
    opened_at: datetime
    shipment: Ref | None
    invoice_document_id: UUID | None
    document_set_id: UUID | None


class CaseEventOut(Schema):
    kind: str
    text: str
    by: str | None
    at: datetime


class CaseDetail(CaseOut):
    detail: str
    owner_id: UUID | None
    resolution: str | None
    resolved_at: datetime | None
    hours_to_resolve: float | None
    version: int
    history: list[CaseEventOut]


class Recommendation(Schema):
    action: str
    label: str
    reason: str
    subject_id: UUID


class InvestigationOut(Schema):
    summary: str
    evidence: list[StatementOut]
    recommendations: list[Recommendation]
    generated_by: str


class DetectOut(Schema):
    opened: int


ActionStatus = Literal["pending", "rejected", "expired", "cancelled", "executed", "failed"]


class ActionIn(Schema):
    action: Literal[
        "reassign_carrier",
        "request_pickup_change",
        "notify_customer",
        "carrier_support_case",
        "escalate_exception",
        "prepare_dispute",
    ]
    subject_id: UUID
    args: dict[str, Any] = Field(default_factory=dict)
    reason: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""
    dry_run: bool = False


class DecisionIn(Schema):
    decision: Literal["approve", "reject"]
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""


class PreviewOut(Schema):
    dry_run: Literal[True] = True
    preview: list[str]


class ActionRequestOut(Schema):
    id: UUID
    action: str
    label: str
    subject_id: UUID
    subject_type: Literal["shipment", "exception", "invoice"]
    subject_label: str
    preview: list[str]
    reason: str
    status: ActionStatus
    requested_by: str | None
    requested_at: datetime
    expires_at: datetime
    decided_by: str | None
    decision_note: str
    executed_at: datetime | None
    result: dict[str, Any] | None
    error: str | None
    can_decide: bool
    can_cancel: bool
