from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints

Email = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, to_lower=True, max_length=320, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
    ),
]
NewPassword = Annotated[str, StringConstraints(min_length=12, max_length=200)]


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
    is_demo: bool
    csrf_token: str
