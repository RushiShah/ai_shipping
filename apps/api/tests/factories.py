from uuid import UUID

from sqlalchemy import select

from app.db import SessionLocal, set_context
from app.identity import service
from app.identity.models import (
    Membership,
    MembershipProject,
    Organization,
    Project,
    Role,
    RolePermission,
    User,
)
from app.identity.passwords import hash_password

PASSWORD = "Passw0rd!2026"


def make_org(name: str) -> Organization:
    with SessionLocal() as db:
        org = service.create_organization(db, name)
        db.add(Project(organization_id=org.id, name=f"{name} project"))
        db.commit()
        return org


def role_id(db, org_id, template_key):
    return db.scalar(
        select(Role.id).where(Role.organization_id == org_id, Role.template_key == template_key)
    )


def make_user(org, template_key: str, email: str | None = None, password: str = PASSWORD) -> User:
    with SessionLocal() as db:
        set_context(db, org_id=org.id)
        email = (email or f"{template_key}-{org.id.hex[:6]}@example.com").lower()
        user = db.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(email=email, full_name=template_key, password_hash=hash_password(password))
            db.add(user)
            db.flush()
        db.add(
            Membership(
                organization_id=org.id, user_id=user.id, role_id=role_id(db, org.id, template_key)
            )
        )
        db.commit()
        return user


def limit_to_projects(org, email: str, project_ids) -> None:
    with SessionLocal() as db:
        set_context(db, org_id=org.id)
        membership = db.scalar(select(Membership).join(User).where(User.email == email))
        membership.all_projects = False
        db.add_all(
            MembershipProject(membership_id=membership.id, project_id=p, organization_id=org.id)
            for p in project_ids
        )
        db.commit()


def add_project(org, name: str) -> UUID:
    with SessionLocal() as db:
        set_context(db, org_id=org.id)
        project = Project(organization_id=org.id, name=name)
        db.add(project)
        db.commit()
        return project.id


def make_custom_role_user(org, email: str, permissions: set[str]) -> None:
    make_user(org, "viewer", email=email)
    with SessionLocal() as db:
        set_context(db, org_id=org.id)
        role = Role(organization_id=org.id, name=f"Custom {email}")
        db.add(role)
        db.flush()
        db.add_all(
            RolePermission(role_id=role.id, organization_id=org.id, permission=p)
            for p in permissions
        )
        membership = db.scalar(select(Membership).join(User).where(User.email == email))
        membership.role_id = role.id
        db.commit()
