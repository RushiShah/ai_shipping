from datetime import datetime
from typing import Any
from uuid import UUID

from app.documents.schemas import ChangeOut
from app.identity.schemas import Schema


class InvoiceUploadOut(Schema):
    id: UUID
    duplicate: bool  # the same file is already among the freight invoices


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
