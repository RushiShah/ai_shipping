import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.identity.models import SessionRecord

COOKIE = "session"
IDLE_TIMEOUT = timedelta(hours=2)
ABSOLUTE_TIMEOUT = timedelta(hours=12)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create(db: Session, user_id: UUID, organization_id: UUID | None) -> tuple[str, SessionRecord]:
    token = secrets.token_urlsafe(32)
    now = datetime.now(UTC)
    record = SessionRecord(
        token_hash=_hash(token),
        csrf_token=secrets.token_urlsafe(32),
        user_id=user_id,
        organization_id=organization_id,
        expires_at=now + ABSOLUTE_TIMEOUT,
        last_seen_at=now,
    )
    db.add(record)
    db.flush()
    return token, record


def find_active(db: Session, token: str) -> SessionRecord | None:
    now = datetime.now(UTC)
    return db.scalar(
        select(SessionRecord).where(
            SessionRecord.token_hash == _hash(token),
            SessionRecord.revoked_at.is_(None),
            SessionRecord.expires_at > now,
            SessionRecord.last_seen_at > now - IDLE_TIMEOUT,
        )
    )


def revoke_token(db: Session, token: str) -> None:
    db.execute(
        update(SessionRecord)
        .where(SessionRecord.token_hash == _hash(token))
        .values(revoked_at=datetime.now(UTC))
    )


def revoke_for_user(db: Session, user_id: UUID, *, keep: UUID | None = None) -> None:
    statement = update(SessionRecord).where(
        SessionRecord.user_id == user_id, SessionRecord.revoked_at.is_(None)
    )
    if keep is not None:
        statement = statement.where(SessionRecord.id != keep)
    db.execute(statement.values(revoked_at=datetime.now(UTC)))
