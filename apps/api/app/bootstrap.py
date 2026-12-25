"""The first organization and its administrator, for a new installation.

    BOOTSTRAP_PASSWORD=... python -m app.bootstrap --organization "Acme" --email you@acme.example

The password is taken from the environment so it does not stay in shell history, and must be
changed at first sign-in.
"""

import argparse
import os
import sys

from sqlalchemy import select

from app import all_models  # noqa: F401
from app.audit import service as audit
from app.db import SessionLocal
from app.identity import service
from app.identity.models import Membership, Project, Role, User
from app.identity.passwords import hash_password


def create(organization: str, email: str, password: str) -> None:
    email = email.strip().lower()
    if len(password) < 12:
        raise ValueError("The password needs at least 12 characters")
    if "@" not in email or not organization.strip():
        raise ValueError("Give an organization name and an email address")
    with SessionLocal() as db:
        if db.scalar(select(User.id).where(User.email == email)):
            raise ValueError(f"There is already a user {email}")
        org = service.create_organization(db, organization.strip())
        db.add(Project(organization_id=org.id, name="Default"))
        user = User(
            email=email,
            full_name="Administrator",
            password_hash=hash_password(password),
            must_change_password=True,
        )
        db.add(user)
        db.flush()
        admin = db.scalar(
            select(Role.id).where(Role.organization_id == org.id, Role.template_key == "org_admin")
        )
        db.add(Membership(organization_id=org.id, user_id=user.id, role_id=admin))
        audit.record(
            db,
            org_id=org.id,
            actor_id=None,
            action="bootstrap",
            entity_type="organization",
            entity_id=org.id,
        )
        db.commit()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--organization", required=True)
    parser.add_argument("--email", required=True)
    args = parser.parse_args()
    try:
        create(args.organization, args.email, os.environ.get("BOOTSTRAP_PASSWORD", ""))
    except ValueError as error:
        sys.exit(str(error))
    print("Created. Sign in and change the password.")


if __name__ == "__main__":
    main()
