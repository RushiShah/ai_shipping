"""Rechecks each organization's shipments on a schedule: silence only shows with time."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.db import set_context
from app.operations import automation, detection
from app.risk import service
from app.risk.models import RiskSettings

INTERVAL = timedelta(minutes=15)


def _claim(sessions: sessionmaker[Session], now: datetime):
    with sessions() as db:
        due = db.scalar(
            select(RiskSettings)
            .where(RiskSettings.next_run_at <= now)
            .order_by(RiskSettings.next_run_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if due is None:
            return None
        due.next_run_at = now + INTERVAL
        db.commit()
        return due.organization_id


def sweep_one(sessions: sessionmaker[Session], now: datetime | None = None) -> bool:
    """Check one organization that is due. False when none was."""
    now = now or datetime.now(UTC)
    org_id = _claim(sessions, now)
    if org_id is None:
        return False
    with sessions() as db:
        service.check_organization(db, org_id, now)
    with sessions() as db:
        set_context(db, org_id=org_id)
        detection.detect(db, org_id, now)
        db.commit()
    with sessions() as db:
        set_context(db, org_id=org_id)
        automation.run(db, org_id, now)
        db.commit()
    return True
