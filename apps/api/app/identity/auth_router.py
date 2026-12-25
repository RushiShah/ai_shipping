from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.audit import service as audit
from app.config import settings
from app.db import get_db, set_context
from app.errors import AppError
from app.identity import repository, sessions
from app.identity.deps import current_session
from app.identity.models import LoginAttempt, Organization, SessionRecord, User
from app.identity.passwords import hash_password, verify_password
from app.identity.schemas import (
    LoginIn,
    Me,
    OrganizationRef,
    PasswordChangeIn,
    SelectOrganizationIn,
    UserRef,
)

router = APIRouter(prefix="/auth", tags=["auth"])

MAX_FAILURES = 5
FAILURE_WINDOW = timedelta(minutes=15)


def _build_me(db: Session, record: SessionRecord) -> Me:
    user = db.get_one(User, record.user_id)
    organizations = repository.user_organizations(user.id)
    organization: Organization | None = None
    permissions: frozenset[str] = frozenset()
    all_projects = False
    if record.organization_id is not None:
        set_context(db, org_id=record.organization_id)
        membership = repository.membership_for(db, record.organization_id, user.id)
        if membership is not None and membership.is_active:
            organization = db.get(Organization, record.organization_id)
            permissions = repository.role_permissions(db, membership.role_id)
            all_projects = membership.all_projects
    return Me(
        user=UserRef.model_validate(user),
        organizations=[OrganizationRef(id=o.id, name=o.name) for o in organizations],
        organization=OrganizationRef(id=organization.id, name=organization.name)
        if organization
        else None,
        permissions=sorted(permissions),
        all_projects=all_projects,
        is_demo=bool(organization and organization.settings.get("is_demo")),
        csrf_token=record.csrf_token,
    )


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)) -> Me:
    # One attempt at a time per address, so parallel guesses cannot slip past the limit.
    db.execute(text("select pg_advisory_xact_lock(hashtext(:email))"), {"email": body.email})
    failures = db.scalar(
        select(func.count())
        .select_from(LoginAttempt)
        .where(
            LoginAttempt.email == body.email,
            LoginAttempt.succeeded.is_(False),
            LoginAttempt.at > datetime.now(UTC) - FAILURE_WINDOW,
        )
    )
    if (failures or 0) >= MAX_FAILURES:
        raise AppError(429, "too_many_attempts", "Too many attempts. Try again in 15 minutes")
    user = db.scalar(select(User).where(User.email == body.email))
    valid = verify_password(user.password_hash if user else None, body.password)
    db.add(LoginAttempt(email=body.email, succeeded=valid))
    if not valid or user is None:
        db.commit()
        raise AppError(401, "invalid_credentials", "Email or password is incorrect")
    organizations = repository.user_organizations(user.id)
    if old := request.cookies.get(sessions.COOKIE):
        sessions.revoke_token(db, old)
    token, record = sessions.create(
        db, user.id, organizations[0].id if len(organizations) == 1 else None
    )
    db.commit()
    response.set_cookie(
        sessions.COOKIE,
        token,
        httponly=True,
        samesite="lax",
        secure=settings.secure_cookies,
        max_age=int(sessions.ABSOLUTE_TIMEOUT.total_seconds()),
    )
    return _build_me(db, record)


@router.get("/me")
def me(record: SessionRecord = Depends(current_session), db: Session = Depends(get_db)) -> Me:
    return _build_me(db, record)


@router.post("/logout", status_code=204)
def logout(
    request: Request,
    response: Response,
    _: SessionRecord = Depends(current_session),
    db: Session = Depends(get_db),
) -> None:
    sessions.revoke_token(db, request.cookies[sessions.COOKIE])
    db.commit()
    response.delete_cookie(sessions.COOKIE)


@router.post("/organization")
def select_organization(
    body: SelectOrganizationIn,
    record: SessionRecord = Depends(current_session),
    db: Session = Depends(get_db),
) -> Me:
    allowed: set[UUID] = {o.id for o in repository.user_organizations(record.user_id)}
    if body.organization_id not in allowed:
        raise AppError(403, "forbidden", "You do not have access to that organization")
    record.organization_id = body.organization_id
    db.commit()
    return _build_me(db, record)


@router.post("/password", status_code=204)
def change_password(
    body: PasswordChangeIn,
    record: SessionRecord = Depends(current_session),
    db: Session = Depends(get_db),
) -> None:
    user = db.get_one(User, record.user_id)
    if not verify_password(user.password_hash, body.current_password):
        raise AppError(400, "wrong_password", "Your current password is incorrect")
    if body.new_password == body.current_password:
        raise AppError(422, "same_password", "Choose a password you have not just used")
    user.password_hash = hash_password(body.new_password)
    user.must_change_password = False
    sessions.revoke_for_user(db, user.id, keep=record.id)
    if record.organization_id is not None:
        set_context(db, org_id=record.organization_id)
        audit.record(
            db,
            org_id=record.organization_id,
            actor_id=user.id,
            action="password_change",
            entity_type="user",
            entity_id=user.id,
        )
    db.commit()
