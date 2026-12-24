from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import Field, StringConstraints

from app.identity.schemas import Schema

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
