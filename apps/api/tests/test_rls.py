import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError, ProgrammingError

from app.audit import service as audit
from app.db import SessionLocal, set_context
from app.identity.models import Membership, Organization, Project, Role
from tests import factories


def count(db, model):
    return db.scalar(select(func.count()).select_from(model))


def test_no_context_sees_no_tenant_rows(db_session, two_orgs):
    for model in (Organization, Project, Role):
        assert count(db_session, model) == 0


def test_context_limits_rows_to_one_org(db_session, two_orgs):
    a, _ = two_orgs
    set_context(db_session, org_id=a.id)
    assert db_session.scalars(select(Project.name)).all() == ["Org A project"]
    assert db_session.scalars(select(Organization.name)).all() == ["Org A"]


def test_cannot_insert_row_for_another_org(db_session, two_orgs):
    a, b = two_orgs
    set_context(db_session, org_id=a.id)
    db_session.add(Project(organization_id=b.id, name="intruder"))
    with pytest.raises(ProgrammingError):
        db_session.flush()


def test_cross_org_role_reference_rejected(db_session, two_orgs):
    a, b = two_orgs
    user = factories.make_user(a, "viewer")
    set_context(db_session, org_id=b.id)
    foreign_role = factories.role_id(db_session, b.id, "viewer")
    db_session.rollback()
    db_session.info.clear()
    set_context(db_session, org_id=a.id)
    db_session.execute(text("delete from memberships"))
    db_session.add(Membership(organization_id=a.id, user_id=user.id, role_id=foreign_role))
    with pytest.raises(IntegrityError):
        db_session.flush()


@pytest.mark.parametrize(
    "statement", ["update audit_logs set action = 'x'", "delete from audit_logs"]
)
def test_audit_rows_cannot_be_updated_or_deleted(db_session, two_orgs, statement):
    a, _ = two_orgs
    set_context(db_session, org_id=a.id)
    audit.record(
        db_session,
        org_id=a.id,
        actor_id=None,
        action="create",
        entity_type="project",
        entity_id=None,
    )
    db_session.commit()
    with pytest.raises(ProgrammingError):
        db_session.execute(text(statement))


def test_context_survives_commit_and_does_not_leak(two_orgs):
    a, _ = two_orgs
    with SessionLocal() as db:
        set_context(db, org_id=a.id)
        assert count(db, Project) == 1
        db.commit()
        assert count(db, Project) == 1
    with SessionLocal() as other:
        assert count(other, Project) == 0


def test_user_reads_own_memberships_only_without_org_context(db_session, two_orgs):
    a, b = two_orgs
    user = factories.make_user(a, "viewer", email="shared@example.com")
    factories.make_user(b, "viewer", email="shared@example.com")
    set_context(db_session, user_id=user.id)
    assert count(db_session, Membership) == 2
    assert count(db_session, Organization) == 2
    set_context(db_session, org_id=a.id)
    assert count(db_session, Membership) == 1
    assert count(db_session, Organization) == 1


def test_models_match_migrations(migrated):
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    from app.db import Base, engine

    with engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"compare_type": True})
        differences = compare_metadata(context, Base.metadata)
    tables = [
        d
        for d in differences
        if d[0] in ("add_table", "remove_table", "add_column", "remove_column")
        and "alembic" not in str(d)
    ]
    assert tables == []
