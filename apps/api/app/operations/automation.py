"""The one thing that happens without a person approving it: an overdue case is escalated.

Off until an administrator turns it on for the organization, and a deployment can stop it for
everyone with AUTOMATION_KILL_SWITCH. It changes the case's status and nothing else."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import service as audit
from app.config import settings
from app.operations.models import AutomationSettings, ExceptionEvent, ShipmentException

BATCH = 50


def run(db: Session, org_id: UUID, now: datetime) -> int:
    """The session's organization context must be set. Commits nothing."""
    if settings.automation_kill_switch:
        return 0
    enabled = db.scalar(
        select(AutomationSettings.escalate_overdue).where(
            AutomationSettings.organization_id == org_id
        )
    )
    if not enabled:
        return 0
    overdue = db.scalars(
        select(ShipmentException)
        .where(
            ShipmentException.organization_id == org_id,
            ShipmentException.status.in_(("open", "in_progress")),
            ShipmentException.due_at < now,
        )
        .order_by(ShipmentException.due_at)
        .limit(BATCH)
        .with_for_update(skip_locked=True)
    ).all()
    for case in overdue:
        case.status, case.version = "escalated", case.version + 1
        db.add(
            ExceptionEvent(
                organization_id=org_id,
                exception_id=case.id,
                kind="status",
                text="Escalated automatically: overdue",
            )
        )
        audit.record(
            db,
            org_id=org_id,
            actor_id=None,
            action="auto_escalate",
            entity_type="exception",
            entity_id=case.id,
        )
    db.flush()
    return len(overdue)
