from datetime import datetime
from uuid import UUID

from sqlalchemy import Computed, String
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models_common import TZ, TenantRow


class Article(TenantRow, Base):
    """A procedure written by the organization. Searched only once approved."""

    __tablename__ = "knowledge_articles"
    title: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(50), default="")
    body: Mapped[str] = mapped_column(String(20000))
    status: Mapped[str] = mapped_column(String(10), default="draft")
    version: Mapped[int] = mapped_column(default=1)
    updated_by: Mapped[UUID | None]
    updated_at: Mapped[datetime] = mapped_column(TZ)
    approved_by: Mapped[UUID | None]
    approved_at: Mapped[datetime | None] = mapped_column(TZ)
    search: Mapped[str] = mapped_column(
        TSVECTOR,
        Computed(
            "setweight(to_tsvector('english', title), 'A') "
            "|| setweight(to_tsvector('english', category), 'B') "
            "|| setweight(to_tsvector('english', body), 'C')",
            persisted=True,
        ),
        deferred=True,
    )
