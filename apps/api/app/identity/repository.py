from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import SessionLocal, set_context
from app.identity.models import Membership, MembershipProject, Organization, RolePermission


def user_organizations(user_id: UUID) -> list[Organization]:
    """Organizations where the user is active. Uses its own session: user context, no org."""
    with SessionLocal() as db:
        set_context(db, user_id=user_id)
        return list(
            db.scalars(
                select(Organization)
                .join(Membership, Membership.organization_id == Organization.id)
                .where(Membership.user_id == user_id, Membership.is_active)
                .order_by(Organization.name)
            )
        )


# The functions below require the session context to be set to `org_id`.


def membership_for(db: Session, org_id: UUID, user_id: UUID) -> Membership | None:
    return db.scalar(
        select(Membership).where(
            Membership.organization_id == org_id, Membership.user_id == user_id
        )
    )


def role_permissions(db: Session, role_id: UUID) -> frozenset[str]:
    return frozenset(
        db.scalars(select(RolePermission.permission).where(RolePermission.role_id == role_id))
    )


def membership_project_ids(db: Session, membership_id: UUID) -> frozenset[UUID]:
    return frozenset(
        db.scalars(
            select(MembershipProject.project_id).where(
                MembershipProject.membership_id == membership_id
            )
        )
    )
