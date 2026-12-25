import secrets
from collections.abc import Iterable
from uuid import UUID, uuid4

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.audit import service as audit
from app.db import set_context
from app.errors import AppError
from app.identity import repository as repo
from app.identity.deps import Context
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
from app.identity.permissions import ALL, ROLE_NAMES, ROLE_TEMPLATES
from app.identity.schemas import (
    MemberCreatedOut,
    MemberCreateIn,
    MemberOut,
    MemberUpdateIn,
    OrganizationOut,
    OrganizationUpdateIn,
    ProjectCreateIn,
    ProjectOut,
    ProjectUpdateIn,
    RoleOut,
)
from app.risk import service as risk
from app.risk.models import RiskSettings


def create_organization(
    db: Session, name: str, settings: dict | None = None, *, org_id: UUID | None = None
) -> Organization:
    """Create an organization with its template roles. Sets the session context to it."""
    org_id = org_id or uuid4()
    set_context(db, org_id=org_id)
    org = Organization(id=org_id, name=name, settings=settings or {})
    db.add(org)
    db.flush()
    for key, permissions in ROLE_TEMPLATES.items():
        role = Role(organization_id=org_id, name=ROLE_NAMES[key], template_key=key)
        db.add(role)
        db.flush()
        db.add_all(
            RolePermission(role_id=role.id, organization_id=org_id, permission=p)
            for p in sorted(permissions)
        )
    db.add(RiskSettings(organization_id=org_id))
    db.flush()
    return org


def _not_found(what: str) -> AppError:
    return AppError(404, "not_found", f"{what} not found")


def _assert_holds(context: Context, permissions: Iterable[str]) -> None:
    """Nobody may hand out, change or take away more than they have themselves."""
    if not set(permissions) <= context.permissions:
        raise AppError(403, "cannot_grant", "This involves permissions you do not have")


def _assert_in_scope(context: Context, all_projects: bool, project_ids: Iterable[UUID]) -> None:
    if context.project_ids is None:
        return
    if all_projects or not set(project_ids) <= context.project_ids:
        raise AppError(403, "cannot_grant", "This involves projects you do not have access to")


def _assert_administrator_remains(context: Context) -> None:
    context.db.flush()
    if not repo.has_administrator(context.db, context.org_id):
        raise AppError(409, "last_admin", "The organization needs at least one administrator")


def _audit(
    context: Context,
    action: str,
    entity_type: str,
    entity_id: UUID,
    before: dict | None = None,
    after: dict | None = None,
) -> None:
    audit.record(
        context.db,
        org_id=context.org_id,
        actor_id=context.user.id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        before=before,
        after=after,
    )


# Members


def member_out(db: Session, membership: Membership, user: User, role: Role) -> MemberOut:
    return MemberOut(
        membership_id=membership.id,
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        role_id=role.id,
        role_name=role.name,
        is_active=membership.is_active,
        all_projects=membership.all_projects,
        project_ids=sorted(repo.membership_project_ids(db, membership.id)),
    )


def _member_snapshot(member: MemberOut) -> dict:
    return member.model_dump(
        mode="json", include={"email", "role_name", "is_active", "all_projects", "project_ids"}
    )


def _assignable_role(context: Context, role_id: UUID) -> Role:
    role = repo.get_role(context.db, context.org_id, role_id)
    if role is None:
        raise _not_found("Role")
    _assert_holds(context, repo.role_permissions(context.db, role.id))
    return role


def _set_projects(context: Context, membership: Membership, project_ids: set[UUID]) -> None:
    for project_id in project_ids:
        if repo.get_project(context.db, context.org_id, project_id) is None:
            raise _not_found("Project")
    context.db.execute(
        delete(MembershipProject).where(MembershipProject.membership_id == membership.id)
    )
    context.db.add_all(
        MembershipProject(membership_id=membership.id, project_id=p, organization_id=context.org_id)
        for p in project_ids
    )
    context.db.flush()


def add_member(context: Context, data: MemberCreateIn) -> MemberCreatedOut:
    db = context.db
    repo.lock_organization(db, context.org_id)
    role = _assignable_role(context, data.role_id)
    project_ids = set() if data.all_projects else set(data.project_ids)
    _assert_in_scope(context, data.all_projects, project_ids)

    user = db.scalar(select(User).where(User.email == data.email))
    temporary_password = None
    if user is None:
        temporary_password = secrets.token_urlsafe(12)
        user = User(
            email=data.email,
            full_name=data.full_name,
            password_hash=hash_password(temporary_password),
            must_change_password=True,
        )
        db.add(user)
        db.flush()
    elif repo.membership_for(db, context.org_id, user.id) is not None:
        raise AppError(409, "already_member", "That person already belongs to this organization")
    # An existing account keeps its password and name: they belong to the person, not to us.

    membership = Membership(
        organization_id=context.org_id,
        user_id=user.id,
        role_id=role.id,
        all_projects=data.all_projects,
    )
    db.add(membership)
    db.flush()
    _set_projects(context, membership, project_ids)
    member = member_out(db, membership, user, role)
    _audit(context, "create", "membership", membership.id, after=_member_snapshot(member))
    db.commit()
    return MemberCreatedOut(member=member, temporary_password=temporary_password)


def update_member(context: Context, membership_id: UUID, data: MemberUpdateIn) -> MemberOut:
    db = context.db
    repo.lock_organization(db, context.org_id)
    membership = repo.get_membership(db, context.org_id, membership_id)
    if membership is None:
        raise _not_found("User")
    user = db.get_one(User, membership.user_id)
    role = db.get_one(Role, membership.role_id)
    current_projects = repo.membership_project_ids(db, membership.id)
    _assert_holds(context, repo.role_permissions(db, role.id))
    _assert_in_scope(context, membership.all_projects, current_projects)
    before = _member_snapshot(member_out(db, membership, user, role))

    if data.role_id is not None:
        role = _assignable_role(context, data.role_id)
        membership.role_id = role.id
    if data.is_active is not None:
        membership.is_active = data.is_active
    if data.all_projects is not None or data.project_ids is not None:
        if data.all_projects is not None:
            membership.all_projects = data.all_projects
        wanted = set(data.project_ids) if data.project_ids is not None else set(current_projects)
        if membership.all_projects:
            wanted = set()
        _assert_in_scope(context, membership.all_projects, wanted)
        _set_projects(context, membership, wanted)

    _assert_administrator_remains(context)
    member = member_out(db, membership, user, role)
    _audit(context, "update", "membership", membership.id, before, _member_snapshot(member))
    db.commit()
    return member


# Roles


def role_out(db: Session, role: Role) -> RoleOut:
    return RoleOut(
        id=role.id,
        name=role.name,
        template_key=role.template_key,
        permissions=sorted(repo.role_permissions(db, role.id)),
    )


def _validate_permissions(context: Context, permissions: list[str]) -> set[str]:
    unknown = sorted(set(permissions) - ALL)
    if unknown:
        raise AppError(422, "unknown_permission", f"Unknown permissions: {', '.join(unknown)}")
    _assert_holds(context, permissions)
    return set(permissions)


def _write_permissions(context: Context, role: Role, permissions: set[str]) -> None:
    context.db.execute(delete(RolePermission).where(RolePermission.role_id == role.id))
    context.db.add_all(
        RolePermission(role_id=role.id, organization_id=context.org_id, permission=p)
        for p in sorted(permissions)
    )
    context.db.flush()


def create_role(context: Context, name: str, permissions: list[str]) -> RoleOut:
    repo.lock_organization(context.db, context.org_id)
    wanted = _validate_permissions(context, permissions)
    if repo.role_name_taken(context.db, context.org_id, name):
        raise AppError(409, "duplicate_name", "A role with that name already exists")
    role = Role(organization_id=context.org_id, name=name)
    context.db.add(role)
    context.db.flush()
    _write_permissions(context, role, wanted)
    created = role_out(context.db, role)
    _audit(
        context, "create", "role", role.id, after={"name": name, "permissions": created.permissions}
    )
    context.db.commit()
    return created


def set_role_permissions(context: Context, role_id: UUID, permissions: list[str]) -> RoleOut:
    repo.lock_organization(context.db, context.org_id)
    role = _assignable_role(context, role_id)
    wanted = _validate_permissions(context, permissions)
    before = sorted(repo.role_permissions(context.db, role.id))
    _write_permissions(context, role, wanted)
    _assert_administrator_remains(context)
    _audit(
        context, "update", "role", role.id, {"permissions": before}, {"permissions": sorted(wanted)}
    )
    context.db.commit()
    return role_out(context.db, role)


# Projects


def create_project(context: Context, data: ProjectCreateIn) -> ProjectOut:
    _assert_in_scope(context, True, ())  # a project-limited user cannot create projects
    repo.lock_organization(context.db, context.org_id)
    if repo.project_name_taken(context.db, context.org_id, data.name, None):
        raise AppError(409, "duplicate_name", "A project with that name already exists")
    project = Project(organization_id=context.org_id, name=data.name)
    context.db.add(project)
    context.db.flush()
    created = ProjectOut.model_validate(project)
    _audit(context, "create", "project", project.id, after=created.model_dump(mode="json"))
    context.db.commit()
    return created


def update_project(context: Context, project_id: UUID, data: ProjectUpdateIn) -> ProjectOut:
    repo.lock_organization(context.db, context.org_id)
    project = repo.get_project(context.db, context.org_id, project_id)
    if project is None or (
        context.project_ids is not None and project.id not in context.project_ids
    ):
        raise _not_found("Project")
    before = ProjectOut.model_validate(project).model_dump(mode="json")
    if data.name is not None:
        if repo.project_name_taken(context.db, context.org_id, data.name, project.id):
            raise AppError(409, "duplicate_name", "A project with that name already exists")
        project.name = data.name
    if data.is_active is not None:
        project.is_active = data.is_active
    updated = ProjectOut.model_validate(project)
    _audit(context, "update", "project", project.id, before, updated.model_dump(mode="json"))
    context.db.commit()
    return updated


# Organization


def organization_out(db: Session, org: Organization) -> OrganizationOut:
    return OrganizationOut(
        stale_hours=risk.stale_limits(db, org.id),
        id=org.id,
        name=org.name,
        duplicate_tracking=org.settings.get("duplicate_tracking", "warn"),
        is_demo=bool(org.settings.get("is_demo")),
        carrier_priority=org.settings.get("carrier_priority", "cost"),
        freight_tolerance=org.settings.get("freight_tolerance", "1.00"),
    )


def update_organization(context: Context, data: OrganizationUpdateIn) -> OrganizationOut:
    org = repo.lock_organization(context.db, context.org_id)
    before = organization_out(context.db, org).model_dump(mode="json")
    if data.name is not None:
        org.name = data.name
    if data.duplicate_tracking is not None:
        org.settings = {**org.settings, "duplicate_tracking": data.duplicate_tracking}
    if data.carrier_priority is not None:
        org.settings = {**org.settings, "carrier_priority": data.carrier_priority}
    if data.freight_tolerance is not None:
        value = f"{data.freight_tolerance:.2f}"
        org.settings = {**org.settings, "freight_tolerance": value}
    if data.stale_hours is not None:
        risk.save_stale_limits(context.db, org.id, data.stale_hours)
    updated = organization_out(context.db, org)
    _audit(context, "update", "organization", org.id, before, updated.model_dump(mode="json"))
    context.db.commit()
    return updated
