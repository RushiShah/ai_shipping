from datetime import date, datetime
from typing import Literal
from uuid import UUID

from app.identity.schemas import Schema

Kind = Literal["shipments", "carriers", "costs", "invoices", "exceptions"]
Format = Literal["csv", "xlsx", "pdf"]


class Filters(Schema):
    date_from: date | None = None
    date_to: date | None = None
    project_id: UUID | None = None
    carrier_id: UUID | None = None
    status: str | None = None
    mode: str | None = None


class ReportOut(Schema):
    kind: Kind
    title: str
    columns: list[str]
    rows: list[list[str]]
    total: int
    truncated: bool
    summary: list[str]
    filters: dict[str, str]
    generated_at: datetime
    generated_by: str


class RunOut(Schema):
    id: UUID
    kind: str
    format: str
    filters: dict[str, str]
    row_count: int
    created_at: datetime
    by: str | None
