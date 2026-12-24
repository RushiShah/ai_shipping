"""Demo organizations and users. Run: `uv run python -m app.demo.seed`. Safe to repeat."""

from typing import NamedTuple
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select

from app.config import settings
from app.db import SessionLocal, set_context
from app.identity import service
from app.identity.models import Membership, Organization, Project, Role, User
from app.identity.passwords import hash_password
from app.identity.permissions import ROLE_NAMES, ROLE_TEMPLATES


class DemoOrganization(NamedTuple):
    users: dict[str, str]  # email -> role template
    projects: tuple[str, ...]


ORGANIZATIONS = {
    "Northwind Logistics (Demo)": DemoOrganization(
        users={f"{key}@northwind.example": key for key in ROLE_TEMPLATES},
        projects=("India Exports", "Gulf Distribution"),
    ),
    "Contoso Freight (Demo)": DemoOrganization(
        users={"admin@contoso.example": "org_admin"},
        projects=("Europe Road", "Transatlantic"),
    ),
}


def run() -> None:
    if settings.env == "production":
        raise RuntimeError("Demo data must never be loaded in production")
    for name, data in ORGANIZATIONS.items():
        _seed_organization(name, data.users, data.projects)


def _seed_organization(name: str, users: dict[str, str], projects: tuple[str, ...]) -> None:
    org_id = uuid5(NAMESPACE_URL, f"demo-organization:{name}")
    with SessionLocal() as db:
        set_context(db, org_id=org_id)
        if db.get(Organization, org_id) is not None:
            return
        service.create_organization(db, name, {"is_demo": True}, org_id=org_id)
        db.add_all(Project(organization_id=org_id, name=p) for p in projects)
        roles = {r.template_key: r.id for r in db.scalars(select(Role))}
        for email, template in users.items():
            user = db.scalar(select(User).where(User.email == email))
            if user is None:
                user = User(
                    email=email,
                    full_name=f"Demo {ROLE_NAMES[template]}",
                    password_hash=hash_password(settings.demo_password),
                )
                db.add(user)
                db.flush()
            db.add(Membership(organization_id=org_id, user_id=user.id, role_id=roles[template]))
        db.commit()


if __name__ == "__main__":
    run()
    print("Demo data ready.")
