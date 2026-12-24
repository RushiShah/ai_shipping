from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select

from app.audit.models import AuditLog
from app.identity.deps import Context, require
from app.identity.models import User
from app.pagination import Page, PageParams, page_params, paginate

router = APIRouter(tags=["audit"])


class AuditOut(BaseModel):
    id: UUID
    created_at: datetime
    actor_id: UUID | None
    actor_name: str | None
    action: str
    entity_type: str
    entity_id: UUID | None
    before: dict[str, Any] | None
    after: dict[str, Any] | None


@router.get("/audit-logs")
def list_audit_logs(
    entity_type: str | None = None,
    actor_id: UUID | None = None,
    context: Context = Depends(require("audit:view")),
    params: PageParams = Depends(page_params),
) -> Page[AuditOut]:
    statement = (
        select(AuditLog, User.full_name)
        .outerjoin(User, User.id == AuditLog.actor_user_id)
        .where(AuditLog.organization_id == context.org_id)
        .order_by(AuditLog.created_at.desc(), AuditLog.id)
    )
    if entity_type:
        statement = statement.where(AuditLog.entity_type == entity_type)
    if actor_id:
        statement = statement.where(AuditLog.actor_user_id == actor_id)
    rows, total = paginate(context.db, statement, params)
    items = [
        AuditOut(
            id=log.id,
            created_at=log.created_at,
            actor_id=log.actor_user_id,
            actor_name=name,
            action=log.action,
            entity_type=log.entity_type,
            entity_id=log.entity_id,
            before=log.before,
            after=log.after,
        )
        for log, name in rows
    ]
    return Page(items=items, total=total, page=params.page, page_size=params.page_size)
