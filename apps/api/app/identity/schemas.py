from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.types import Mode

Email = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, to_lower=True, max_length=320, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
    ),
]
NewPassword = Annotated[str, StringConstraints(min_length=12, max_length=200)]

StaleHours = Annotated[int, Field(ge=1, le=720)]


class Schema(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")


class LoginIn(Schema):
    # Not `Email`: any wrong input must get the same 401 as a wrong password.
    email: Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, max_length=320)]
    password: Annotated[str, StringConstraints(max_length=200)]


class SelectOrganizationIn(Schema):
    organization_id: UUID


class PasswordChangeIn(Schema):
    current_password: Annotated[str, StringConstraints(max_length=200)]
    new_password: NewPassword


class OrganizationRef(Schema):
    id: UUID
    name: str


class UserRef(Schema):
    id: UUID
    email: str
    full_name: str
    must_change_password: bool


class Me(Schema):
    user: UserRef
    organizations: list[OrganizationRef]
    organization: OrganizationRef | None
    permissions: list[str]
    all_projects: bool  # false for members limited to some projects
    is_demo: bool
    csrf_token: str


Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
RoleName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
DuplicatePolicy = Literal["warn", "block"]


class MemberOut(Schema):
    membership_id: UUID
    user_id: UUID
    email: str
    full_name: str
    role_id: UUID
    role_name: str
    is_active: bool
    all_projects: bool
    project_ids: list[UUID]


class MemberCreateIn(Schema):
    email: Email
    full_name: Name
    role_id: UUID
    all_projects: bool = True
    project_ids: list[UUID] = []


class MemberUpdateIn(Schema):
    role_id: UUID | None = None
    is_active: bool | None = None
    all_projects: bool | None = None
    project_ids: list[UUID] | None = None


class MemberCreatedOut(Schema):
    member: MemberOut
    temporary_password: str | None


class RoleOut(Schema):
    id: UUID
    name: str
    template_key: str | None
    permissions: list[str]


class RoleCreateIn(Schema):
    name: RoleName
    permissions: list[str]


class RolePermissionsIn(Schema):
    permissions: list[str]


class ProjectOut(Schema):
    id: UUID
    name: str
    is_active: bool


class ProjectCreateIn(Schema):
    name: Name


class ProjectUpdateIn(Schema):
    name: Name | None = None
    is_active: bool | None = None


CarrierPriority = Literal["cost", "speed", "reliability"]


Tolerance = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]


class OrganizationOut(Schema):
    id: UUID
    name: str
    duplicate_tracking: DuplicatePolicy
    is_demo: bool
    stale_hours: dict[Mode, int]
    carrier_priority: CarrierPriority
    freight_tolerance: str  # in the currency of the invoice being checked


class OrganizationUpdateIn(Schema):
    name: Name | None = None
    duplicate_tracking: DuplicatePolicy | None = None
    stale_hours: dict[Mode, StaleHours] | None = None
    carrier_priority: CarrierPriority | None = None
    freight_tolerance: Tolerance | None = None
