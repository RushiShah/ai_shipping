from datetime import date, datetime
from typing import Any

from sqlalchemy import Index, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models_common import TZ, TenantRow, same_org
from app.shipments.models import ShipmentChild


class RiskAssessment(ShipmentChild, Base):
    """A finding as it stood when it changed. Never edited."""

    __tablename__ = "risk_assessments"
    assessed_at: Mapped[datetime] = mapped_column(TZ)
    level: Mapped[str] = mapped_column(String(10))
    score: Mapped[int]
    confidence: Mapped[str] = mapped_column(String(10))
    factors: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    window_from: Mapped[date | None]
    window_to: Mapped[date | None]
    basis: Mapped[dict[str, Any]] = mapped_column(JSONB)
    trigger: Mapped[str] = mapped_column(String(10))  # event | edit | sweep
    __table_args__ = (
        same_org("shipment_id", "shipments"),
        Index("ix_risk_assessments_shipment", "organization_id", "shipment_id", "assessed_at"),
    )


class RiskSettings(TenantRow, Base):
    """One row per organization: its stale limits and when it is next checked."""

    __tablename__ = "risk_settings"
    stale_hours: Mapped[dict[str, int]] = mapped_column(JSONB, default=dict, server_default="{}")
    next_run_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
    __table_args__ = (UniqueConstraint("organization_id"),)
