"""Demo exceptions, found by the real detection, and one action waiting for approval."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.identity.models import Membership, Role
from app.operations import detection
from app.operations.approvals import LIFETIME
from app.operations.models import ActionRequest, ShipmentException
from app.shipments.models import Shipment


def clear(db: Session, org_id: UUID) -> None:
    db.execute(delete(ActionRequest).where(ActionRequest.organization_id == org_id))
    db.execute(delete(ShipmentException).where(ShipmentException.organization_id == org_id))


def seed(db: Session, org_id: UUID) -> None:
    """Safe to repeat: detection opens nothing twice, and one request is enough."""
    now = datetime.now(UTC)
    detection.detect(db, org_id, now)
    if db.scalar(select(ActionRequest.id).where(ActionRequest.organization_id == org_id).limit(1)):
        return
    operator = db.scalar(
        select(Membership.user_id)
        .join(Role, Role.id == Membership.role_id)
        .where(Membership.organization_id == org_id, Role.template_key == "operator")
        .limit(1)
    )
    case = db.scalars(
        select(ShipmentException)
        .where(
            ShipmentException.organization_id == org_id,
            ShipmentException.category == "delivery_delay",
        )
        .order_by(ShipmentException.title)
        .limit(1)
    ).first()
    if operator is None or case is None or case.shipment_id is None:
        return
    shipment = db.get_one(Shipment, case.shipment_id)
    message = "Your delivery is running late. We are following it up with the carrier."
    db.add(
        ActionRequest(
            organization_id=org_id,
            action="notify_customer",
            subject_id=shipment.id,
            subject_label=shipment.reference,
            subject_version=shipment.version,
            project_id=shipment.project_id,
            args={"message": message},
            preview=[
                f"A message about {shipment.reference} to the consignee: {message}",
                "No email is sent: delivery is simulated.",
            ],
            reason="The estimate has passed",
            requested_by=operator,
            expires_at=now + LIFETIME + timedelta(days=27),  # demo data should not lapse soon
        )
    )
    db.flush()
