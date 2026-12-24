from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.orm import Session

from app.config import settings
from app.db import SessionLocal, set_context
from app.documents.models import Document, DocumentJob, DocumentSet
from app.identity.models import Project


def add_document(org) -> Document:
    with SessionLocal() as db:
        set_context(db, org_id=org.id)
        project = db.scalar(select(Project.id))
        document_set = DocumentSet(organization_id=org.id, project_id=project)
        db.add(document_set)
        db.flush()
        document = Document(
            organization_id=org.id,
            set_id=document_set.id,
            filename="a.pdf",
            content_type="application/pdf",
            size_bytes=1,
            sha256="0" * 64,
            storage_key=f"{org.id}/{uuid4().hex}",
        )
        db.add(document)
        db.flush()
        db.add(DocumentJob(organization_id=org.id, document_id=document.id))
        db.commit()
        return document


def count(db, table: str) -> int:
    return db.execute(text(f"select count(*) from {table}")).scalar_one()


@pytest.fixture
def worker_db():
    engine = create_engine(settings.worker_database_url)
    with Session(engine) as session:
        yield session
    engine.dispose()


def test_documents_are_invisible_without_the_organization_context(two_orgs):
    a, b = two_orgs
    add_document(a)
    for org_id in (b.id, None):
        with SessionLocal() as db:
            if org_id:
                set_context(db, org_id=org_id)
            assert count(db, "documents") == 0
            assert count(db, "document_sets") == 0
            assert count(db, "document_jobs") == 0


def test_a_document_cannot_join_another_organizations_set(two_orgs):
    a, b = two_orgs
    theirs = add_document(a).set_id
    with SessionLocal() as db:
        set_context(db, org_id=b.id)
        db.add(
            Document(
                organization_id=b.id,
                set_id=theirs,
                filename="b.pdf",
                content_type="application/pdf",
                size_bytes=1,
                sha256="0" * 64,
                storage_key="x",
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()


def test_the_worker_sees_jobs_but_no_documents_until_it_sets_a_context(two_orgs, worker_db):
    a, _ = two_orgs
    add_document(a)
    assert count(worker_db, "document_jobs") == 1
    assert count(worker_db, "documents") == 0
    set_context(worker_db, org_id=a.id)
    assert count(worker_db, "documents") == 1


@pytest.mark.parametrize("table", ["users", "shipment_parties", "sessions", "memberships"])
def test_the_worker_cannot_read_anything_else(table, worker_db):
    with pytest.raises(ProgrammingError):
        count(worker_db, table)


def test_upgrading_gives_existing_organizations_the_new_permissions(two_orgs):
    config = Config("alembic.ini")
    command.downgrade(config, "0002")
    owner = create_engine(settings.migration_database_url)
    held = text(
        "select r.template_key, rp.permission from role_permissions rp "
        "join roles r on r.id = rp.role_id where rp.permission like 'documents:%'"
    )
    with SessionLocal() as db:
        set_context(db, org_id=two_orgs[0].id)
        db.execute(text("delete from role_permissions where permission like 'documents:%'"))
        db.commit()
    command.upgrade(config, "head")
    with SessionLocal() as db:
        set_context(db, org_id=two_orgs[0].id)
        rows = db.execute(held).all()
    assert {p for key, p in rows if key == "operator"} == {
        "documents:view",
        "documents:create",
        "documents:update",
    }
    assert {p for key, p in rows if key == "viewer"} == {"documents:view"}
    with owner.connect() as connection:
        forced = connection.execute(
            text(
                "select bool_and(relforcerowsecurity) from pg_class "
                "where relname in ('roles', 'role_permissions')"
            )
        ).scalar_one()
    owner.dispose()
    assert forced is True
