from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from sqlalchemy import select

from app.audit import service as audit
from app.config import settings
from app.identity.deps import Context, require
from app.identity.schemas import Schema
from app.operations.models import AutomationSettings

router = APIRouter(prefix="/automation", tags=["automation"])

manage = require("automation:manage")


class AutomationIn(Schema):
    escalate_overdue: bool


class AutomationOut(Schema):
    escalate_overdue: bool
    stopped_by_deployment: bool


def _current(context: Context) -> AutomationSettings | None:
    return context.db.scalar(
        select(AutomationSettings).where(AutomationSettings.organization_id == context.org_id)
    )


def _out(row: AutomationSettings | None) -> AutomationOut:
    return AutomationOut(
        escalate_overdue=bool(row and row.escalate_overdue),
        stopped_by_deployment=settings.automation_kill_switch,
    )


@router.get("")
def get_automation(context: Context = Depends(manage)) -> AutomationOut:
    return _out(_current(context))


@router.put("")
def set_automation(body: AutomationIn, context: Context = Depends(manage)) -> AutomationOut:
    row = _current(context)
    if row is None:
        row = AutomationSettings(organization_id=context.org_id)
        context.db.add(row)
    before = bool(row.escalate_overdue)
    row.escalate_overdue = body.escalate_overdue
    row.updated_by, row.updated_at = context.user.id, datetime.now(UTC)
    context.db.flush()
    audit.log(
        context,
        "update_automation",
        "automation",
        row.id,
        before={"escalate_overdue": before},
        after={"escalate_overdue": body.escalate_overdue},
    )
    out = _out(row)
    context.db.commit()
    return out
