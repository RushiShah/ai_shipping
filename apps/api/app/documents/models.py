"""Document sets, stored files, readings, corrections and the reading queue."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import ForeignKeyConstraint, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models_common import TZ, TenantRow, same_org


class DocumentSet(TenantRow, Base):
    """The documents for one consignment: one project, at most one shipment."""

    __tablename__ = "document_sets"
    project_id: Mapped[UUID]
    shipment_id: Mapped[UUID | None]
    link_kind: Mapped[str | None]  # 'created' or 'attached'
    created_by: Mapped[UUID | None]
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
    __table_args__ = (
        UniqueConstraint("id", "organization_id"),
        same_org("project_id", "projects"),
        ForeignKeyConstraint(
            ["shipment_id", "organization_id"], ["shipments.id", "shipments.organization_id"]
        ),
    )


class Document(TenantRow, Base):
    __tablename__ = "documents"
    # A freight invoice belongs to no set; the database enforces exactly that.
    set_id: Mapped[UUID | None]
    filename: Mapped[str]
    content_type: Mapped[str]
    size_bytes: Mapped[int]
    sha256: Mapped[str]
    storage_key: Mapped[str]
    status: Mapped[str] = mapped_column(default="queued")
    doc_type: Mapped[str | None]
    error: Mapped[str | None]
    data: Mapped[dict | None] = mapped_column(JSONB)
    checked: Mapped[list] = mapped_column(JSONB, default=list)
    # The data as it was under each other type this document has had.
    shelved: Mapped[dict] = mapped_column(JSONB, default=dict)
    version: Mapped[int] = mapped_column(default=1)
    uploaded_by: Mapped[UUID | None]
    uploaded_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
    confirmed_by: Mapped[UUID | None]
    confirmed_at: Mapped[datetime | None] = mapped_column(TZ)
    __table_args__ = (
        UniqueConstraint("id", "organization_id"),
        same_org("set_id", "document_sets"),
    )


class DocumentExtraction(TenantRow, Base):
    """What the reader returned for one attempt. Never edited."""

    __tablename__ = "document_extractions"
    document_id: Mapped[UUID]
    attempt: Mapped[int]
    extractor: Mapped[str]
    doc_type: Mapped[str]
    data: Mapped[dict] = mapped_column(JSONB)
    confidence: Mapped[dict] = mapped_column(JSONB)
    pages: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=func.clock_timestamp())
    __table_args__ = (same_org("document_id", "documents"),)


class DocumentChange(TenantRow, Base):
    __tablename__ = "document_changes"
    document_id: Mapped[UUID]
    path: Mapped[str]
    old: Mapped[str | None]
    new: Mapped[str | None]
    changed_by: Mapped[UUID | None]
    changed_at: Mapped[datetime] = mapped_column(TZ, server_default=func.clock_timestamp())
    __table_args__ = (same_org("document_id", "documents"),)


class DocumentJob(TenantRow, Base):
    """Queue entry. Holds ids only: the worker may see these across organizations."""

    __tablename__ = "document_jobs"
    document_id: Mapped[UUID] = mapped_column(unique=True)
    attempts: Mapped[int] = mapped_column(default=0)
    run_after: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
    locked_at: Mapped[datetime | None] = mapped_column(TZ)
    __table_args__ = (same_org("document_id", "documents"),)
