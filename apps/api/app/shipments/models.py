from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import ForeignKey, Index, Numeric, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models_common import TZ, TenantRow, same_org

Money = Numeric(14, 2)
Measure = Numeric(12, 3)


class Shipment(TenantRow, Base):
    __tablename__ = "shipments"
    project_id: Mapped[UUID]
    reference: Mapped[str] = mapped_column(String(64))
    tracking_number: Mapped[str] = mapped_column(String(64), default="")
    mode: Mapped[str] = mapped_column(String(20))
    service_level: Mapped[str] = mapped_column(String(50), default="")
    status: Mapped[str] = mapped_column(String(30))
    carrier_id: Mapped[UUID | None]
    carrier_service_id: Mapped[UUID | None]
    origin_city: Mapped[str] = mapped_column(String(100))
    origin_country: Mapped[str] = mapped_column(String(2))
    destination_city: Mapped[str] = mapped_column(String(100))
    destination_country: Mapped[str] = mapped_column(String(2))
    planned_pickup: Mapped[date | None]
    estimated_delivery: Mapped[date | None]
    estimate_at_pickup: Mapped[date | None]
    actual_delivery: Mapped[date | None]
    declared_value: Mapped[Decimal | None] = mapped_column(Money)
    declared_currency: Mapped[str | None] = mapped_column(String(3))
    data_origin: Mapped[str] = mapped_column(String(10))
    version: Mapped[int] = mapped_column(default=1, server_default="1")
    status_event_time: Mapped[datetime | None] = mapped_column(TZ)
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
    deleted_at: Mapped[datetime | None] = mapped_column(TZ)
    # The current delay risk. Refreshed by app.risk and never counted as an edit.
    risk_level: Mapped[str | None] = mapped_column(String(10))
    risk_score: Mapped[int | None]
    risk_stale: Mapped[bool] = mapped_column(default=False, server_default="false")
    risk_checked_at: Mapped[datetime | None] = mapped_column(TZ)
    risk: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    __table_args__ = (
        UniqueConstraint("id", "organization_id"),
        UniqueConstraint("organization_id", "reference"),
        same_org("project_id", "projects", None),
        same_org("carrier_id", "carriers", None),
        same_org("carrier_service_id", "carrier_services", None),
        Index("ix_shipments_org_status", "organization_id", "status"),
        Index("ix_shipments_org_risk", "organization_id", "risk_level"),
        Index("ix_shipments_org_created", "organization_id", "created_at"),
        Index("ix_shipments_carrier_tracking", "organization_id", "carrier_id", "tracking_number"),
    )


class ShipmentChild(TenantRow):
    shipment_id: Mapped[UUID] = mapped_column(index=True)


class ShipmentParty(ShipmentChild, Base):
    __tablename__ = "shipment_parties"
    role: Mapped[str] = mapped_column(String(20))  # shipper | consignee
    name: Mapped[str] = mapped_column(String(200))
    contact: Mapped[str] = mapped_column(String(200), default="")
    email: Mapped[str] = mapped_column(String(320), default="")
    phone: Mapped[str] = mapped_column(String(50), default="")
    __table_args__ = (same_org("shipment_id", "shipments"),)


class ShipmentAddress(ShipmentChild, Base):
    __tablename__ = "shipment_addresses"
    kind: Mapped[str] = mapped_column(String(20))  # pickup | delivery
    line1: Mapped[str] = mapped_column(String(300))
    city: Mapped[str] = mapped_column(String(100), default="")
    region: Mapped[str] = mapped_column(String(100), default="")
    postal_code: Mapped[str] = mapped_column(String(20), default="")
    country: Mapped[str] = mapped_column(String(2), default="")
    __table_args__ = (same_org("shipment_id", "shipments"),)


class ShipmentItem(ShipmentChild, Base):
    __tablename__ = "shipment_items"
    description: Mapped[str] = mapped_column(String(300))
    quantity: Mapped[int]
    unit_value: Mapped[Decimal | None] = mapped_column(Money)
    currency: Mapped[str | None] = mapped_column(String(3))
    country_of_origin: Mapped[str] = mapped_column(String(2), default="")
    __table_args__ = (same_org("shipment_id", "shipments"),)


class ShipmentPackage(ShipmentChild, Base):
    __tablename__ = "shipment_packages"
    count: Mapped[int]
    weight: Mapped[Decimal] = mapped_column(Measure)
    weight_unit: Mapped[str] = mapped_column(String(2))
    length: Mapped[Decimal | None] = mapped_column(Measure)
    width: Mapped[Decimal | None] = mapped_column(Measure)
    height: Mapped[Decimal | None] = mapped_column(Measure)
    dimension_unit: Mapped[str | None] = mapped_column(String(2))
    __table_args__ = (same_org("shipment_id", "shipments"),)


class ShipmentNote(ShipmentChild, Base):
    __tablename__ = "shipment_notes"
    author_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    body: Mapped[str] = mapped_column(String(4000))
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
    __table_args__ = (same_org("shipment_id", "shipments"),)


class ShipmentCost(ShipmentChild, Base):
    __tablename__ = "shipment_costs"
    kind: Mapped[str] = mapped_column(String(10))  # quoted | estimated | actual
    amount: Mapped[Decimal] = mapped_column(Money)
    currency: Mapped[str] = mapped_column(String(3))
    # 'invoice': recorded by approving freight invoices, and only that is ever overwritten.
    source: Mapped[str] = mapped_column(String(10), default="manual", server_default="manual")
    __table_args__ = (
        UniqueConstraint("shipment_id", "kind", "currency"),
        same_org("shipment_id", "shipments"),
    )


class ShipmentEstimate(ShipmentChild, Base):
    __tablename__ = "shipment_estimates"
    estimated_delivery: Mapped[date]
    source: Mapped[str] = mapped_column(String(20))
    set_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
    __table_args__ = (same_org("shipment_id", "shipments"),)


class StatusHistory(ShipmentChild, Base):
    __tablename__ = "shipment_status_history"
    from_status: Mapped[str | None] = mapped_column(String(30))
    to_status: Mapped[str] = mapped_column(String(30))
    changed_at: Mapped[datetime] = mapped_column(TZ)
    changed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    source: Mapped[str] = mapped_column(String(20))
    __table_args__ = (same_org("shipment_id", "shipments"),)
