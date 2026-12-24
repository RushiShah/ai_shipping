from datetime import date
from decimal import Decimal

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, delete, select, text
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.orm import Session

from app.carriers.models import Carrier, CarrierService
from app.config import settings
from app.db import SessionLocal, set_context
from app.pricing.models import RateCard, ShipmentPrice
from app.shipments.models import Shipment
from tests.test_rls_risk import add_shipment, count


def add_card(org) -> RateCard:
    with SessionLocal() as db:
        set_context(db, org_id=org.id)
        carrier = Carrier(organization_id=org.id, name="C", code="C1", modes=["road"])
        db.add(carrier)
        db.flush()
        service = CarrierService(
            organization_id=org.id,
            carrier_id=carrier.id,
            name="Road",
            mode="road",
            service_level="standard",
            transit_days=3,
        )
        db.add(service)
        db.flush()
        card = RateCard(organization_id=org.id, **card_values(service.id))
        db.add(card)
        db.commit()
        return card


def card_values(service_id) -> dict:
    return {
        "carrier_service_id": service_id,
        "origin_country": "IN",
        "destination_country": "AE",
        "currency": "USD",
        "valid_from": date(2026, 1, 1),
        "valid_to": date(2026, 12, 31),
        "minimum_charge": Decimal("80.00"),
        "divisor": 3000,
        "bands": [{"up_to_kg": None, "per_kg": "1.5"}],
        "surcharges": [],
    }


def a_price(org_id, shipment_id, card_id) -> ShipmentPrice:
    return ShipmentPrice(
        organization_id=org_id,
        shipment_id=shipment_id,
        rate_card_id=card_id,
        priced_on=date(2026, 3, 1),
        basis={},
        lines=[],
        total=Decimal("80.00"),
        currency="USD",
        reason="auto",
    )


def priced(org) -> tuple[RateCard, Shipment]:
    card, shipment = add_card(org), add_shipment(org)
    with SessionLocal() as db:
        set_context(db, org_id=org.id)
        db.add(a_price(org.id, shipment.id, card.id))
        db.commit()
    return card, shipment


def test_rates_and_prices_are_invisible_without_the_organization_context(two_orgs):
    a, b = two_orgs
    priced(a)
    for org_id, expected in ((a.id, 1), (b.id, 0), (None, 0)):
        with SessionLocal() as db:
            if org_id:
                set_context(db, org_id=org_id)
            assert count(db, "rate_cards") == expected
            assert count(db, "shipment_prices") == expected


def test_a_card_cannot_use_another_organizations_service(two_orgs):
    a, b = two_orgs
    theirs = add_card(a).carrier_service_id
    with SessionLocal() as db:
        set_context(db, org_id=b.id)
        db.add(RateCard(organization_id=b.id, **card_values(theirs)))
        with pytest.raises(IntegrityError):
            db.commit()


def test_a_price_cannot_use_another_organizations_card(two_orgs):
    a, b = two_orgs
    theirs, mine = add_card(a), add_shipment(b)
    with SessionLocal() as db:
        set_context(db, org_id=b.id)
        db.add(a_price(b.id, mine.id, theirs.id))
        with pytest.raises(IntegrityError):
            db.commit()


def test_a_used_card_cannot_be_deleted_until_its_shipments_are_gone(two_orgs):
    a, _ = two_orgs
    card, shipment = priced(a)
    with SessionLocal() as db:
        set_context(db, org_id=a.id)
        with pytest.raises(IntegrityError):
            db.execute(delete(RateCard).where(RateCard.id == card.id))
        db.rollback()
        db.execute(delete(Shipment).where(Shipment.id == shipment.id))
        assert db.scalar(select(ShipmentPrice.id)) is None
        db.execute(delete(Carrier))
        assert db.scalar(select(RateCard.id)) is None


@pytest.mark.parametrize("table", ["rate_cards", "shipment_prices"])
def test_the_worker_cannot_read_rates_or_prices(table):
    engine = create_engine(settings.worker_database_url)
    with Session(engine) as db, pytest.raises(ProgrammingError):
        db.execute(text(f"select 1 from {table}"))
    engine.dispose()


def test_the_migration_can_be_undone_and_redone(two_orgs):
    config = Config("alembic.ini")
    command.downgrade(config, "0005")
    command.upgrade(config, "head")
    add_card(two_orgs[0])
