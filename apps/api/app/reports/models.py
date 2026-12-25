from datetime import datetime
from uuid import UUID

from sqlalchemy import String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models_common import TZ, TenantRow


class ReportRun(TenantRow, Base):
    """Who took which report away, with which filters."""

    __tablename__ = "report_runs"
    kind: Mapped[str] = mapped_column(String(20))
    format: Mapped[str] = mapped_column(String(5))
    filters: Mapped[dict] = mapped_column(JSONB)
    row_count: Mapped[int]
    user_id: Mapped[UUID]
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=func.clock_timestamp())
