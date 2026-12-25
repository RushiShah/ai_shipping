"""Operational problems, their history, and actions waiting for a person to approve."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Index, String, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models_common import TZ, TenantRow, same_org


class ShipmentException(TenantRow, Base):
    __tablename__ = "shipment_exceptions"
    category: Mapped[str] = mapped_column(String(30))
    severity: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(12), default="open")
    title: Mapped[str] = mapped_column(String(200))
    detail: Mapped[str] = mapped_column(String(2000), default="")
    owner_id: Mapped[UUID | None]
    due_at: Mapped[datetime] = mapped_column(TZ)
    project_id: Mapped[UUID | None]  # none: only for members with every project
    shipment_id: Mapped[UUID | None]
    invoice_document_id: Mapped[UUID | None]
    document_set_id: Mapped[UUID | None]
    source: Mapped[str] = mapped_column(String(12))  # manual | detection | automation
    dedupe_key: Mapped[str | None] = mapped_column(String(100))
    resolution: Mapped[str | None] = mapped_column(String(2000))
    opened_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
    resolved_at: Mapped[datetime | None] = mapped_column(TZ)
    version: Mapped[int] = mapped_column(default=1)
    __table_args__ = (
        UniqueConstraint("id", "organization_id"),
        same_org("shipment_id", "shipments"),
        same_org("project_id", "projects", None),
        Index("ix_exceptions_status", "organization_id", "status", "due_at"),
        Index(
            "uq_exceptions_open_problem",
            "organization_id",
            "dedupe_key",
            unique=True,
            postgresql_where=text("resolved_at is null and dedupe_key is not null"),
        ),
    )


class ExceptionEvent(TenantRow, Base):
    """The activity history, comments included. Only ever added to."""

    __tablename__ = "exception_events"
    exception_id: Mapped[UUID] = mapped_column(index=True)
    kind: Mapped[str] = mapped_column(String(12))
    text: Mapped[str] = mapped_column(String(2000), default="")
    user_id: Mapped[UUID | None]
    at: Mapped[datetime] = mapped_column(TZ, server_default=func.clock_timestamp())
    __table_args__ = (same_org("exception_id", "shipment_exceptions"),)


class ActionRequest(TenantRow, Base):
    __tablename__ = "action_requests"
    action: Mapped[str] = mapped_column(String(30))
    subject_id: Mapped[UUID]
    subject_label: Mapped[str] = mapped_column(String(200))
    subject_version: Mapped[int]
    project_id: Mapped[UUID | None]
    args: Mapped[dict[str, Any]] = mapped_column(JSONB)
    preview: Mapped[list[str]] = mapped_column(JSONB)
    reason: Mapped[str] = mapped_column(String(1000), default="")
    status: Mapped[str] = mapped_column(String(10), default="pending")
    requested_by: Mapped[UUID]
    requested_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(TZ)
    decided_by: Mapped[UUID | None]
    decided_at: Mapped[datetime | None] = mapped_column(TZ)
    decision_note: Mapped[str] = mapped_column(String(1000), default="")
    executed_at: Mapped[datetime | None] = mapped_column(TZ)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    error: Mapped[str | None] = mapped_column(String(300))
    __table_args__ = (
        UniqueConstraint("id", "organization_id"),
        Index("ix_action_requests_status", "organization_id", "status", "requested_at"),
        Index(
            "uq_action_requests_pending",
            "organization_id",
            "action",
            "subject_id",
            unique=True,
            postgresql_where=text("status = 'pending'"),
        ),
    )


class AutomationSettings(TenantRow, Base):
    """What an organization lets happen without approval. No row means nothing."""

    __tablename__ = "automation_settings"
    escalate_overdue: Mapped[bool] = mapped_column(default=False, server_default="false")
    updated_by: Mapped[UUID | None]
    updated_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
    __table_args__ = (UniqueConstraint("organization_id"),)
