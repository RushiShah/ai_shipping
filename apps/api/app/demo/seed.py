"""Demo organizations and users. Run: `uv run python -m app.demo.seed`. Safe to repeat."""

from typing import NamedTuple
from uuid import NAMESPACE_URL, UUID, uuid5

from sqlalchemy import select

from app.config import settings
from app.db import SessionLocal, set_context
from app.demo import documents, freight, knowledge, logistics, operations
from app.identity import service
from app.identity.models import Membership, Organization, Project, Role, User
from app.identity.passwords import hash_password
from app.identity.permissions import ROLE_NAMES, ROLE_TEMPLATES


class DemoOrganization(NamedTuple):
    users: dict[str, str]  # email -> role template
    projects: tuple[str, ...]
    prefix: str  # shipment reference prefix
    share: float  # of settings.demo_shipments


ORGANIZATIONS = {
    "Northwind Logistics (Demo)": DemoOrganization(
        users={f"{key}@northwind.example": key for key in ROLE_TEMPLATES},
        projects=("India Exports", "Gulf Distribution"),
        prefix="NW",
        share=0.7,
    ),
    "Contoso Freight (Demo)": DemoOrganization(
        users={"admin@contoso.example": "org_admin"},
        projects=("Europe Road", "Transatlantic"),
        prefix="CT",
        share=0.3,
    ),
}


def run() -> None:
    if settings.env == "production":
        raise RuntimeError("Demo data must never be loaded in production")
    for name, data in ORGANIZATIONS.items():
        _seed_organization(name, data.users, data.projects)
        with SessionLocal() as db:
            set_context(db, org_id=demo_org_id(name))
            count, prefix = plan_for(name)
            logistics.seed(db, demo_org_id(name), count, prefix)
            documents.seed(db, demo_org_id(name))
            freight.seed(db, demo_org_id(name))
            operations.seed(db, demo_org_id(name))
            knowledge.seed(db, demo_org_id(name))
            db.commit()


def demo_org_id(name: str) -> UUID:
    return uuid5(NAMESPACE_URL, f"demo-organization:{name}")


def plan_for(name: str) -> tuple[int, str]:
    """How many shipments a demo organization gets, and their reference prefix."""
    data = ORGANIZATIONS.get(name) or next(iter(ORGANIZATIONS.values()))
    return round(settings.demo_shipments * data.share), data.prefix


def _seed_organization(name: str, users: dict[str, str], projects: tuple[str, ...]) -> None:
    org_id = demo_org_id(name)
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
