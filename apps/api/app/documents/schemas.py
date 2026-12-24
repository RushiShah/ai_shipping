from datetime import datetime
from uuid import UUID

from app.identity.schemas import Schema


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


class DocumentDetail(DocumentSummary):
    pass


class UploadOut(Schema):
    document: DocumentSummary
    set_id: UUID
    duplicate: bool  # the same file is already in this project
