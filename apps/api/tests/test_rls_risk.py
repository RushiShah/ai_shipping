from datetime import UTC, date, datetime

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.orm import Session

from app.config import settings
from app.db import SessionLocal, set_context
from app.identity.models import Project
from app.risk.models import RiskAssessment
from app.shipments.models import Shipment


def add_shipment(org) -> Shipment:
    with SessionLocal() as db:
        set_context(db, org_id=org.id)
        shipment = Shipment(
            organization_id=org.id,
            project_id=db.scalar(select(Project.id)),
            reference="R-1",
            mode="road",
            status="in_transit",
            origin_city="Pune",
            origin_country="IN",
            destination_city="Dubai",
            destination_country="AE",
            planned_pickup=date(2026, 3, 1),
            data_origin="manual",
        )
        db.add(shipment)
        db.commit()
        return shipment


def assessment(org_id, shipment_id) -> RiskAssessment:
    return RiskAssessment(
        organization_id=org_id,
        shipment_id=shipment_id,
        assessed_at=datetime.now(UTC),
        level="low",
        score=0,
        confidence="high",
        factors=[],
        basis={},
        trigger="event",
    )


def count(db, table: str) -> int:
    return db.execute(text(f"select count(*) from {table}")).scalar_one()


@pytest.fixture
def worker_db():
    engine = create_engine(settings.worker_database_url)
    with Session(engine) as session:
        yield session
    engine.dispose()


def test_assessments_are_invisible_without_the_organization_context(two_orgs):
    a, b = two_orgs
    shipment = add_shipment(a)
    with SessionLocal() as db:
        set_context(db, org_id=a.id)
        db.add(assessment(a.id, shipment.id))
        db.commit()
    for org_id, expected in ((a.id, 1), (b.id, 0), (None, 0)):
        with SessionLocal() as db:
            if org_id:
                set_context(db, org_id=org_id)
            assert count(db, "risk_assessments") == expected


def test_an_assessment_cannot_point_at_another_organizations_shipment(two_orgs):
    a, b = two_orgs
    theirs = add_shipment(a).id
    with SessionLocal() as db:
        set_context(db, org_id=b.id)
        db.add(assessment(b.id, theirs))
        with pytest.raises(IntegrityError):
            db.commit()


def test_the_worker_sees_every_schedule_but_no_shipments_until_it_sets_a_context(
    two_orgs, worker_db
):
    a, _ = two_orgs
    add_shipment(a)
    assert count(worker_db, "risk_settings") == 2
    assert count(worker_db, "shipments") == 0
    set_context(worker_db, org_id=a.id)
    assert count(worker_db, "shipments") == 1


def test_the_worker_may_write_only_the_risk_columns(two_orgs, worker_db):
    a, _ = two_orgs
    add_shipment(a)
    set_context(worker_db, org_id=a.id)
    worker_db.execute(text("update shipments set risk_level = 'high', risk_stale = true"))
    worker_db.commit()
    with pytest.raises(ProgrammingError):
        worker_db.execute(text("update shipments set status = 'delivered'"))


@pytest.mark.parametrize("table", ["users", "organizations", "shipment_notes"])
def test_the_worker_still_cannot_read_private_tables(table, worker_db):
    with pytest.raises(ProgrammingError):
        worker_db.execute(text(f"select 1 from {table}"))


def test_every_organization_gets_a_schedule_row(two_orgs, worker_db):
    assert count(worker_db, "risk_settings") == 2
    worker_db.rollback()
    config = Config("alembic.ini")
    command.downgrade(config, "0004")
    command.upgrade(config, "head")
    assert count(worker_db, "risk_settings") == 2
    owner = create_engine(settings.migration_database_url)
    with owner.connect() as connection:
        forced = connection.execute(
            text("select relforcerowsecurity from pg_class where relname = 'organizations'")
        ).scalar_one()
    owner.dispose()
    assert forced
