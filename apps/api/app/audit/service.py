from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.audit.models import AuditLog
from app.logging import correlation_id


def record(
    db: Session,
    *,
    org_id: UUID,
    actor_id: UUID | None,
    action: str,
    entity_type: str,
    entity_id: UUID | None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
) -> None:
    """Add an audit row to the caller's transaction, so it commits or fails with the change."""
    db.add(
        AuditLog(
            organization_id=org_id,
            actor_user_id=actor_id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            before=before,
            after=after,
            correlation_id=correlation_id.get(),
        )
    )
