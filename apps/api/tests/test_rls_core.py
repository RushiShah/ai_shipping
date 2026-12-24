from datetime import date

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.carriers.models import Carrier
from app.db import set_context
from app.identity.models import Project
from app.shipments.models import Shipment

TENANT = """
select c.relname, c.relrowsecurity and c.relforcerowsecurity
from pg_class c join pg_namespace n on n.oid = c.relnamespace
join pg_attribute a on a.attrelid = c.oid and a.attname = 'organization_id'
where n.nspname = 'public' and c.relkind = 'r' and c.relname <> 'sessions'
"""


def test_every_tenant_table_has_forced_rls(db_session):
    tables = dict(db_session.execute(text(TENANT)).all())
    assert {"carriers", "shipments", "shipment_events", "shipment_costs"} <= set(tables)
    assert [name for name, forced in tables.items() if not forced] == []


def shipment(org_id, project_id, **extra):
    return Shipment(
        organization_id=org_id,
        project_id=project_id,
        reference="R-1",
        mode="road",
        status="draft",
        origin_city="Pune",
        origin_country="IN",
        destination_city="Dubai",
        destination_country="AE",
        data_origin="manual",
        planned_pickup=date(2026, 1, 1),
        **extra,
    )


@pytest.mark.parametrize("foreign", ["project", "carrier"])
def test_shipment_cannot_reference_another_orgs_records(db_session, two_orgs, foreign):
    a, b = two_orgs
    set_context(db_session, org_id=b.id)
    their_project = db_session.scalar(select(Project.id))
    carrier = Carrier(organization_id=b.id, name="B Carrier", code="BC", modes=["road"])
    db_session.add(carrier)
    db_session.commit()
    set_context(db_session, org_id=a.id)
    mine = db_session.scalar(select(Project.id))
    if foreign == "project":
        db_session.add(shipment(a.id, their_project))
    else:
        db_session.add(shipment(a.id, mine, carrier_id=carrier.id))
    with pytest.raises(IntegrityError):
        db_session.flush()
