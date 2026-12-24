"""Database access. Every transaction carries the tenant context used by row-level security."""

from collections.abc import Iterator
from uuid import UUID

from sqlalchemy import Connection, create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, SessionTransaction, sessionmaker

from app.config import settings

engine = create_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(engine, expire_on_commit=False)

_SET_CONTEXT = text(
    "select set_config('app.current_org', :org, true), set_config('app.current_user', :user, true)"
)


class Base(DeclarativeBase):
    pass


def _params(session: Session) -> dict[str, str]:
    return {
        "org": str(session.info.get("org_id") or ""),
        "user": str(session.info.get("user_id") or ""),
    }


@event.listens_for(Session, "after_begin")
def _apply_context(session: Session, _tx: SessionTransaction, connection: Connection) -> None:
    # Transaction-local, so nothing survives on a pooled connection.
    connection.execute(_SET_CONTEXT, _params(session))


def set_context(
    session: Session, *, org_id: UUID | None = None, user_id: UUID | None = None
) -> None:
    """Set the tenant context for this session, including transactions started later."""
    if org_id is not None:
        session.info["org_id"] = org_id
    if user_id is not None:
        session.info["user_id"] = user_id
    if session.in_transaction():
        session.flush()
        session.execute(_SET_CONTEXT, _params(session))


def get_db() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session
