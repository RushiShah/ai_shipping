from datetime import datetime
from uuid import UUID

from sqlalchemy import String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models_common import TZ, TenantRow, same_org


class ComplianceReview(TenantRow, Base):
    """The last review of one shipment, with what was found when it was made."""

    __tablename__ = "compliance_reviews"
    shipment_id: Mapped[UUID] = mapped_column(unique=True)
    status: Mapped[str] = mapped_column(String(16))
    note: Mapped[str] = mapped_column(String(1000), default="")
    reviewed_by: Mapped[UUID]
    reviewed_at: Mapped[datetime] = mapped_column(TZ)
    shipment_version: Mapped[int]
    rules_version: Mapped[str] = mapped_column(String(20))
    findings: Mapped[list] = mapped_column(JSONB)
    __table_args__ = (same_org("shipment_id", "shipments"),)
