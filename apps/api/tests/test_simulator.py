from sqlalchemy import func, select

from app.carriers.models import Carrier
from app.config import settings
from app.db import SessionLocal, set_context
from app.demo import seed, simulator
from app.shipments import status
from app.shipments.models import Shipment, StatusHistory
from app.tracking.models import ShipmentEvent
from tests import factories
from tests.helpers import API, code, login

NORTHWIND = "Northwind Logistics (Demo)"


def org_session(name=NORTHWIND):
    db = SessionLocal()
    set_context(db, org_id=seed.demo_org_id(name))
    return db


def count(db, model, *where):
    return db.scalar(select(func.count()).select_from(model).where(*where))


def admin(client):
    seed.run()
    login(client, "org_admin@northwind.example", settings.demo_password)


def total(client, **params):
    return client.get(f"{API}/shipments", params=params).json()["total"]


def test_seed_covers_every_flag_and_is_consistent(client):
    admin(client)
    seed.run()
    with org_session() as db:
        assert count(db, Carrier) == 4 and count(db, Shipment) == 28
        for shipment in db.scalars(select(Shipment)):
            last = db.scalars(
                select(StatusHistory.to_status)
                .where(StatusHistory.shipment_id == shipment.id)
                .order_by(StatusHistory.changed_at.desc())
                .limit(1)
            ).one()
            assert last == shipment.status, shipment.reference
            assert (shipment.actual_delivery is not None) == (shipment.status == "delivered")
        assert count(db, ShipmentEvent, ShipmentEvent.event_time > func.now()) == 0
    with org_session("Contoso Freight (Demo)") as db:
        assert count(db, Shipment) == 12
    for flag in ("delayed", "at_risk", "in_transit", "pending_pickup", "exception"):
        assert total(client, flag=flag) > 0, flag
    assert total(client, status="delivered") > 0


def test_simulate_adds_only_simulator_events_with_valid_transitions(client):
    admin(client)
    with org_session() as db:
        before = count(db, ShipmentEvent)
    assert client.post(f"{API}/demo/simulate", json={"steps": 21}).status_code == 422
    r = client.post(f"{API}/demo/simulate", json={"steps": 3})
    assert r.status_code == 200 and r.json()["events"] > 0
    with org_session() as db:
        new = db.scalars(select(ShipmentEvent).where(ShipmentEvent.source == "simulator")).all()
        assert len(new) == r.json()["events"] == count(db, ShipmentEvent) - before
        assert all(e.applied and e.code in status.EVENT_STATUS for e in new)


def test_same_data_and_seed_give_the_same_events(client):
    admin(client)

    def run():
        client.post(f"{API}/demo/reset")
        with org_session() as db:
            simulator.advance(db, seed.demo_org_id(NORTHWIND), steps=2, seed=7)
            db.commit()
            return sorted(
                db.execute(
                    select(Shipment.reference, ShipmentEvent.code)
                    .join(Shipment, Shipment.id == ShipmentEvent.shipment_id)
                    .where(ShipmentEvent.source == "simulator")
                ).all()
            )

    first = run()
    assert first and run() == first


def test_reset_rebuilds_only_this_demo_organization(client):
    admin(client)
    project = client.get(f"{API}/projects").json()["items"][0]["id"]
    body = {
        "project_id": project,
        "reference": "MINE",
        "mode": "road",
        "origin_city": "Pune",
        "origin_country": "IN",
        "destination_city": "Dubai",
        "destination_country": "AE",
    }
    assert client.post(f"{API}/shipments", json=body).status_code == 201
    with org_session("Contoso Freight (Demo)") as db:
        theirs = sorted(db.scalars(select(Shipment.id)).all())
    assert client.post(f"{API}/demo/reset").status_code == 204
    assert total(client) == 28 and total(client, q="MINE") == 0
    with org_session("Contoso Freight (Demo)") as db:
        assert sorted(db.scalars(select(Shipment.id)).all()) == theirs


def test_demo_actions_are_refused_outside_demo_organizations(client):
    org = factories.make_org("Real Co")
    factories.make_user(org, "org_admin", email="real@example.com")
    login(client, "real@example.com")
    for path, body in (("/demo/reset", None), ("/demo/simulate", {"steps": 1})):
        r = client.post(API + path, json=body)
        assert r.status_code == 403 and code(r) == "not_demo"
