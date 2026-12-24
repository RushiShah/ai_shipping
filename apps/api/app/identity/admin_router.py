from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import select

from app.identity import repository as repo
from app.identity import service
from app.identity.deps import Context, require
from app.identity.models import Organization, Project, Role
from app.identity.permissions import ALL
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
    RoleCreateIn,
    RoleOut,
    RolePermissionsIn,
)
from app.pagination import Page, PageParams, page_params, paginate

router = APIRouter(tags=["administration"])


@router.get("/users")
def list_users(
    context: Context = Depends(require("users:view")), params: PageParams = Depends(page_params)
) -> Page[MemberOut]:
    rows, total = paginate(context.db, repo.members_query(context.org_id), params)
    items = [service.member_out(context.db, m, u, r) for m, u, r in rows]
    return Page(items=items, total=total, page=params.page, page_size=params.page_size)


@router.post("/users", status_code=201)
def create_user(
    body: MemberCreateIn, context: Context = Depends(require("users:create"))
) -> MemberCreatedOut:
    return service.add_member(context, body)


@router.patch("/users/{membership_id}")
def update_user(
    membership_id: UUID,
    body: MemberUpdateIn,
    context: Context = Depends(require("users:update")),
) -> MemberOut:
    return service.update_member(context, membership_id, body)


@router.get("/permissions")
def list_permissions(_: Context = Depends(require("roles:view"))) -> list[str]:
    return sorted(ALL)


@router.get("/roles")
def list_roles(
    context: Context = Depends(require("roles:view")), params: PageParams = Depends(page_params)
) -> Page[RoleOut]:
    statement = select(Role).where(Role.organization_id == context.org_id).order_by(Role.name)
    rows, total = paginate(context.db, statement, params)
    items = [service.role_out(context.db, role) for (role,) in rows]
    return Page(items=items, total=total, page=params.page, page_size=params.page_size)


@router.post("/roles", status_code=201)
def create_role(body: RoleCreateIn, context: Context = Depends(require("roles:create"))) -> RoleOut:
    return service.create_role(context, body.name, body.permissions)


@router.put("/roles/{role_id}/permissions")
def set_role_permissions(
    role_id: UUID,
    body: RolePermissionsIn,
    context: Context = Depends(require("roles:update")),
) -> RoleOut:
    return service.set_role_permissions(context, role_id, body.permissions)


@router.get("/projects")
def list_projects(
    context: Context = Depends(require("projects:view")),
    params: PageParams = Depends(page_params),
) -> Page[ProjectOut]:
    statement = (
        select(Project).where(Project.organization_id == context.org_id).order_by(Project.name)
    )
    if context.project_ids is not None:
        statement = statement.where(Project.id.in_(context.project_ids))
    rows, total = paginate(context.db, statement, params)
    items = [ProjectOut.model_validate(project) for (project,) in rows]
    return Page(items=items, total=total, page=params.page, page_size=params.page_size)


@router.post("/projects", status_code=201)
def create_project(
    body: ProjectCreateIn, context: Context = Depends(require("projects:create"))
) -> ProjectOut:
    return service.create_project(context, body)


@router.patch("/projects/{project_id}")
def update_project(
    project_id: UUID,
    body: ProjectUpdateIn,
    context: Context = Depends(require("projects:update")),
) -> ProjectOut:
    return service.update_project(context, project_id, body)


@router.get("/organization")
def get_organization(context: Context = Depends(require("organization:view"))) -> OrganizationOut:
    organization = context.db.get_one(Organization, context.org_id)
    return service.organization_out(context.db, organization)


@router.patch("/organization")
def update_organization(
    body: OrganizationUpdateIn, context: Context = Depends(require("organization:update"))
) -> OrganizationOut:
    return service.update_organization(context, body)
