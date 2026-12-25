"""Carrier invoices as confirmed, what the checks found, and who did what."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import Index, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models_common import TZ, TenantRow, same_org
from app.shipments.models import Money


class FreightInvoice(TenantRow, Base):
    """One per confirmed invoice file. The header as last confirmed."""

    __tablename__ = "freight_invoices"
    document_id: Mapped[UUID] = mapped_column(unique=True)
    carrier_id: Mapped[UUID]
    invoice_number: Mapped[str]
    number_key: Mapped[str]  # for finding the same invoice sent twice
    carrier_name: Mapped[str]  # as on the invoice when the carrier was settled
    invoice_date: Mapped[date]
    currency: Mapped[str] = mapped_column(String(3))
    tax: Mapped[Decimal | None] = mapped_column(Money)
    total: Mapped[Decimal] = mapped_column(Money)
    status: Mapped[str] = mapped_column(String(12), default="in_review")
    version: Mapped[int] = mapped_column(default=1)
    run: Mapped[int] = mapped_column(default=0)  # the current run of checks
    recommendation: Mapped[str | None] = mapped_column(String(10))
    recommendation_note: Mapped[str | None]
    recommended_by: Mapped[UUID | None]
    recommended_at: Mapped[datetime | None] = mapped_column(TZ)
    returned_note: Mapped[str | None]
    decided_by: Mapped[UUID | None]
    decided_at: Mapped[datetime | None] = mapped_column(TZ)
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
    __table_args__ = (
        UniqueConstraint("id", "organization_id"),
        same_org("document_id", "documents"),
        same_org("carrier_id", "carriers", None),
        Index("ix_freight_invoices_number", "organization_id", "carrier_id", "number_key"),
    )


class _OfInvoice(TenantRow):
    invoice_id: Mapped[UUID] = mapped_column(index=True)


class FreightSection(_OfInvoice, Base):
    """The part of an invoice that bills one shipment."""

    __tablename__ = "freight_sections"
    row_id: Mapped[str]
    position: Mapped[int]
    tracking_number: Mapped[str | None]
    reference: Mapped[str | None]
    billed_kg: Mapped[Decimal | None]
    shipment_id: Mapped[UUID | None] = mapped_column(index=True)
    manual: Mapped[bool] = mapped_column(default=False)  # a person chose the shipment
    problem: Mapped[str | None] = mapped_column(String(10))  # 'ambiguous'
    expected: Mapped[Decimal | None] = mapped_column(Money)  # the agreed total, when checked
    __table_args__ = (
        UniqueConstraint("id", "organization_id"),
        same_org("invoice_id", "freight_invoices"),
        same_org("shipment_id", "shipments", None),
    )


class FreightLine(_OfInvoice, Base):
    __tablename__ = "freight_lines"
    section_id: Mapped[UUID | None]  # none: not tied to a shipment
    row_id: Mapped[str]
    position: Mapped[int]
    name: Mapped[str]
    charge_key: Mapped[str]
    kind: Mapped[str] = mapped_column(String(10))  # freight | surcharge
    amount: Mapped[Decimal] = mapped_column(Money)
    __table_args__ = (
        same_org("invoice_id", "freight_invoices"),
        same_org("section_id", "freight_sections"),
    )


class FreightFlag(_OfInvoice, Base):
    """One finding of one run. Earlier runs are kept; only judgements are ever added."""

    __tablename__ = "freight_flags"
    run: Mapped[int]
    position: Mapped[int] = mapped_column(default=0)
    kind: Mapped[str] = mapped_column(String(20))
    section_row: Mapped[str | None]
    line_row: Mapped[str | None]
    shipment_id: Mapped[UUID | None]
    billed: Mapped[Decimal | None]
    expected: Mapped[Decimal | None]
    price_id: Mapped[UUID | None]
    message: Mapped[str]
    judgement: Mapped[str | None] = mapped_column(String(10))  # valid | invalid | needs_info
    note: Mapped[str | None]
    judged_by: Mapped[UUID | None]
    judged_at: Mapped[datetime | None] = mapped_column(TZ)
    __table_args__ = (same_org("invoice_id", "freight_invoices"),)


class FreightAction(_OfInvoice, Base):
    """Who did what: the history, and who may not approve."""

    __tablename__ = "freight_actions"
    user_id: Mapped[UUID | None]
    action: Mapped[str] = mapped_column(String(12))
    note: Mapped[str | None]
    at: Mapped[datetime] = mapped_column(TZ, server_default=func.clock_timestamp())
    __table_args__ = (same_org("invoice_id", "freight_invoices"),)
