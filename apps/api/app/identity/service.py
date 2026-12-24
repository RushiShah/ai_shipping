from uuid import uuid4

from sqlalchemy.orm import Session

from app.db import set_context
from app.identity.models import Organization, Role, RolePermission
from app.identity.permissions import ROLE_NAMES, ROLE_TEMPLATES


def create_organization(db: Session, name: str, settings: dict | None = None) -> Organization:
    """Create an organization with its template roles. Sets the session context to it."""
    org_id = uuid4()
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
    db.flush()
    return org
