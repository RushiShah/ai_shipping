from datetime import datetime
from uuid import UUID

from sqlalchemy import String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models_common import TZ, TenantRow, same_org


class Carrier(TenantRow, Base):
    __tablename__ = "carriers"
    name: Mapped[str] = mapped_column(String(200))
    code: Mapped[str] = mapped_column(String(20))
    modes: Mapped[list[str]] = mapped_column(ARRAY(String(20)))
    service_regions: Mapped[str] = mapped_column(String(500), default="")
    contact_name: Mapped[str] = mapped_column(String(200), default="")
    contact_email: Mapped[str] = mapped_column(String(320), default="")
    is_active: Mapped[bool] = mapped_column(default=True, server_default="true")
    data_origin: Mapped[str] = mapped_column(String(10), default="manual")
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
    __table_args__ = (UniqueConstraint("id", "organization_id"),)


class CarrierService(TenantRow, Base):
    __tablename__ = "carrier_services"
    carrier_id: Mapped[UUID]
    name: Mapped[str] = mapped_column(String(100))
    mode: Mapped[str] = mapped_column(String(20))
    service_level: Mapped[str] = mapped_column(String(50))
    transit_days: Mapped[int]
    is_active: Mapped[bool] = mapped_column(default=True, server_default="true")
    __table_args__ = (
        UniqueConstraint("id", "organization_id"),
        UniqueConstraint("carrier_id", "name"),
        same_org("carrier_id", "carriers"),
    )
