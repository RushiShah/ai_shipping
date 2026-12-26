"""Opens a case for each operational problem the records show. Deterministic, repeatable."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import or_, select, text
from sqlalchemy.orm import Session

from app.invoices.models import FreightInvoice
from app.operations.models import ExceptionEvent, ShipmentException
from app.shipments import repository as repo
from app.shipments import status
from app.shipments.models import Shipment

DUE = {"critical": 1, "high": 2, "medium": 5, "low": 10}  # days to deal with it
QUIET = timedelta(days=7)  # a case just closed is not opened again straight away

_BY_STATUS = {
    "customs_hold": ("customs_hold", "high", "is held at customs"),
    "delivery_attempted": ("failed_delivery", "medium", "had a failed delivery attempt"),
    "damaged": ("damaged", "critical", "is reported damaged"),
    "lost": ("lost", "critical", "is reported lost"),
    "exception": ("carrier_failure", "high", "is in exception"),
}


def due_at(severity: str, opened: datetime) -> datetime:
    return opened + timedelta(days=DUE[severity])


def _problems(shipment: Shipment, today) -> list[tuple[str, str, str]]:
    """(category, severity, what is wrong) for one open shipment."""
    found = []
    if shipment.status in _BY_STATUS:
        found.append(_BY_STATUS[shipment.status])
    estimated = shipment.estimated_delivery
    if shipment.status == "delayed" or (estimated and estimated < today):
        late = (today - estimated).days if estimated else 0
        found.append(
            (
                "delivery_delay",
                "high" if late > 3 else "medium",
                f"is {late} days past its estimate" if late > 0 else "is delayed",
            )
        )
    elif shipment.risk_level == "high":
        found.append(("delivery_delay", "medium", "is at high risk of being late"))
    if shipment.risk_stale:
        found.append(("no_movement", "medium", "has had no tracking update for too long"))
    return found


def detect(db: Session, org_id: UUID, now: datetime | None = None) -> int:
    """Open what is missing. The session's organization context must be set. Commits nothing."""
    now = now or datetime.now(UTC)
    today = now.date()
    # One run at a time for an organization, so two cannot open the same case. Held to commit.
    db.execute(
        text("select pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": f"detect:{org_id}"}
    )
    known = set(
        db.scalars(
            select(ShipmentException.dedupe_key).where(
                ShipmentException.organization_id == org_id,
                ShipmentException.dedupe_key.is_not(None),
                or_(
                    ShipmentException.resolved_at.is_(None),
                    ShipmentException.resolved_at > now - QUIET,
                ),
            )
        )
    )
    opened = []

    def add(category: str, severity: str, subject: UUID, title: str, **links) -> None:
        key = f"{category}:{subject}"
        if key in known:
            return
        known.add(key)
        opened.append(
            ShipmentException(
                organization_id=org_id,
                category=category,
                severity=severity,
                title=title[:200],
                due_at=due_at(severity, now),
                source="detection",
                dedupe_key=key,
                **links,
            )
        )

    shipments = db.scalars(
        select(Shipment).where(
            Shipment.organization_id == org_id,
            Shipment.deleted_at.is_(None),
            Shipment.status.not_in(sorted(status.FINAL - {"lost"})),
            or_(
                Shipment.status.in_(tuple(_BY_STATUS)),
                repo.delayed(today),
                Shipment.risk_level == "high",
                Shipment.risk_stale,
            ),
        )
    )
    for shipment in shipments:
        for category, severity, what in _problems(shipment, today):
            add(
                category,
                severity,
                shipment.id,
                f"{shipment.reference} {what}",
                shipment_id=shipment.id,
                project_id=shipment.project_id,
            )
    disputed = db.execute(
        select(FreightInvoice.document_id, FreightInvoice.invoice_number).where(
            FreightInvoice.organization_id == org_id, FreightInvoice.status == "disputed"
        )
    )
    for document_id, number in disputed:
        add(
            "unexpected_charge",
            "medium",
            document_id,
            f"Invoice {number} is disputed with the carrier",
            invoice_document_id=document_id,
        )
    db.add_all(opened)
    db.flush()
    db.add_all(
        ExceptionEvent(
            organization_id=org_id,
            exception_id=case.id,
            kind="created",
            text="Opened by detection",
        )
        for case in opened
    )
    db.flush()
    return len(opened)
