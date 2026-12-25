import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.db import get_db, set_context
from app.errors import AppError
from app.identity import repository, sessions
from app.identity.models import Membership, SessionRecord, User
from app.identity.permissions import ALL

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


@dataclass
class Context:
    """Who is calling, in which organization, and what they may do. Read on every request."""

    db: Session
    user: User
    org_id: UUID
    membership: Membership
    permissions: frozenset[str]
    project_ids: frozenset[UUID] | None  # None means all projects


def current_session(request: Request, db: Session = Depends(get_db)) -> SessionRecord:
    token = request.cookies.get(sessions.COOKIE)
    record = sessions.find_active(db, token) if token else None
    if record is None:
        raise AppError(401, "not_authenticated", "Sign in to continue")
    if request.method not in SAFE_METHODS:
        supplied = request.headers.get("X-CSRF-Token", "")
        if not secrets.compare_digest(supplied.encode(), record.csrf_token.encode()):
            raise AppError(403, "csrf_failed", "Your session changed. Reload the page and retry")
    record.last_seen_at = datetime.now(UTC)
    db.commit()
    return record


def current_context(
    record: SessionRecord = Depends(current_session), db: Session = Depends(get_db)
) -> Context:
    if record.organization_id is None:
        raise AppError(403, "no_organization", "Choose an organization first")
    user = db.get_one(User, record.user_id)
    if user.must_change_password:
        raise AppError(403, "password_change_required", "Change your temporary password first")
    set_context(db, org_id=record.organization_id)
    membership = repository.membership_for(db, record.organization_id, user.id)
    if membership is None or not membership.is_active:
        raise AppError(403, "membership_inactive", "You no longer have access to this organization")
    return Context(
        db=db,
        user=user,
        org_id=record.organization_id,
        membership=membership,
        permissions=repository.role_permissions(db, membership.role_id),
        project_ids=None
        if membership.all_projects
        else repository.membership_project_ids(db, membership.id),
    )


def require(permission: str) -> Callable[..., Context]:
    """Dependency: the caller's context, only if their role grants `permission`."""
    assert permission in ALL, f"unknown permission {permission}"

    def dependency(context: Context = Depends(current_context)) -> Context:
        if permission not in context.permissions:
            raise AppError(403, "forbidden", "You do not have permission to do this")
        return context

    return dependency


def require_invoices(action: str) -> Callable[..., Context]:
    """An invoice can bill any project's shipments, so it needs access to all of them."""
    allowed = require(f"invoices:{action}")

    def dependency(context: Context = Depends(current_context)) -> Context:
        allowed(context)
        if context.project_ids is not None:
            raise AppError(403, "forbidden", "Invoices need access to all projects")
        return context

    return dependency
