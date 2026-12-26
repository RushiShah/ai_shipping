"""Cases and action requests carry their shipment's project, so they must move with it."""

from uuid import UUID

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from app.operations.models import ActionRequest, ShipmentException


def move_shipment(db: Session, shipment_id: UUID, project_id: UUID) -> None:
    cases = select(ShipmentException.id).where(ShipmentException.shipment_id == shipment_id)
    db.execute(
        update(ActionRequest)
        .where(or_(ActionRequest.subject_id == shipment_id, ActionRequest.subject_id.in_(cases)))
        .values(project_id=project_id)
    )
    db.execute(
        update(ShipmentException)
        .where(ShipmentException.shipment_id == shipment_id)
        .values(project_id=project_id)
    )
