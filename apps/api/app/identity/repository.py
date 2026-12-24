from uuid import UUID

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.db import SessionLocal, set_context
from app.identity.models import (
    Membership,
    MembershipProject,
    Organization,
    Project,
    Role,
    RolePermission,
    User,
)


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


def lock_organization(db: Session, org_id: UUID) -> Organization:
    """Serializes changes to members and roles within one organization."""
    return db.scalars(select(Organization).where(Organization.id == org_id).with_for_update()).one()


def members_query(org_id: UUID) -> Select:
    return (
        select(Membership, User, Role)
        .join(User, User.id == Membership.user_id)
        .join(Role, Role.id == Membership.role_id)
        .where(Membership.organization_id == org_id)
        .order_by(User.email)
    )


def get_membership(db: Session, org_id: UUID, membership_id: UUID) -> Membership | None:
    return db.scalar(
        select(Membership).where(
            Membership.organization_id == org_id, Membership.id == membership_id
        )
    )


def get_role(db: Session, org_id: UUID, role_id: UUID) -> Role | None:
    return db.scalar(select(Role).where(Role.organization_id == org_id, Role.id == role_id))


def role_name_taken(db: Session, org_id: UUID, name: str) -> bool:
    return (
        db.scalar(
            select(Role.id).where(
                Role.organization_id == org_id, func.lower(Role.name) == name.lower()
            )
        )
        is not None
    )


def get_project(db: Session, org_id: UUID, project_id: UUID) -> Project | None:
    return db.scalar(
        select(Project).where(Project.organization_id == org_id, Project.id == project_id)
    )


def project_name_taken(db: Session, org_id: UUID, name: str, other_than: UUID | None) -> bool:
    statement = select(Project.id).where(
        Project.organization_id == org_id, func.lower(Project.name) == name.lower()
    )
    if other_than is not None:
        statement = statement.where(Project.id != other_than)
    return db.scalar(statement) is not None


def has_administrator(db: Session, org_id: UUID) -> bool:
    """True if an active member with every project can still manage both users and roles.

    A project-limited member does not count: they cannot restore anyone's full access.
    """
    found = db.scalar(
        select(Membership.id)
        .join(RolePermission, RolePermission.role_id == Membership.role_id)
        .where(
            Membership.organization_id == org_id,
            Membership.is_active,
            Membership.all_projects,
            RolePermission.permission.in_(("users:update", "roles:update")),
        )
        .group_by(Membership.id)
        .having(func.count() == 2)
        .limit(1)
    )
    return found is not None
