from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import ForeignKey, Index, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models_common import TZ, TenantRow, same_org
from app.shipments.models import Money, ShipmentChild


class RateCard(TenantRow, Base):
    """What one carrier service charges on one route for a period."""

    __tablename__ = "rate_cards"
    carrier_service_id: Mapped[UUID]
    origin_country: Mapped[str] = mapped_column(String(2))
    destination_country: Mapped[str] = mapped_column(String(2))
    currency: Mapped[str] = mapped_column(String(3))
    valid_from: Mapped[date]
    valid_to: Mapped[date]
    minimum_charge: Mapped[Decimal] = mapped_column(Money)
    divisor: Mapped[int]
    bands: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    surcharges: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    data_origin: Mapped[str] = mapped_column(String(10), default="manual")
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
    __table_args__ = (
        UniqueConstraint("id", "organization_id"),
        same_org("carrier_service_id", "carrier_services"),
        Index("ix_rate_cards_route", "organization_id", "origin_country", "destination_country"),
    )


class ShipmentPrice(ShipmentChild, Base):
    """The expected price as it was worked out. Its amounts are never edited."""

    __tablename__ = "shipment_prices"
    rate_card_id: Mapped[UUID] = mapped_column(index=True)
    priced_on: Mapped[date]
    basis: Mapped[dict[str, Any]] = mapped_column(JSONB)  # packages and weights used
    lines: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    total: Mapped[Decimal] = mapped_column(Money)
    currency: Mapped[str] = mapped_column(String(3))
    reason: Mapped[str] = mapped_column(String(10))  # auto | manual
    # Set when the shipment changed before pickup and no price could replace this one.
    superseded: Mapped[bool] = mapped_column(default=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=func.clock_timestamp())
    created_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (
        same_org("shipment_id", "shipments"),
        same_org("rate_card_id", "rate_cards", None),
    )
