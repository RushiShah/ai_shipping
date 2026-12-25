from decimal import Decimal
from uuid import UUID

import pytest
from sqlalchemy import func, select

from app.carriers.models import CarrierService
from app.config import settings
from app.db import set_context
from app.demo import seed
from app.demo.data import BUSY_ROUTES
from app.documents import samples
from app.identity.models import User
from app.pricing.models import RateCard, ShipmentPrice
from app.shipments.models import Shipment, ShipmentCost
from app.shipments.repository import today
from tests.document_helpers import read_all
from tests.helpers import API, login
from tests.invoice_helpers import CLEAN, PROBLEMS, confirm, kinds, sent


def test_seed_is_repeatable(client, db_session):
    seed.run()
    seed.run()
    assert db_session.scalar(select(func.count()).select_from(User)) == 7
    me = login(client, "org_admin@northwind.example", settings.demo_password)
    assert me["organization"]["name"] == "Northwind Logistics (Demo)" and me["is_demo"] is True
    assert client.get(f"{API}/users").json()["total"] == 6
    assert client.get(f"{API}/projects").json()["total"] == 2


def test_every_template_has_a_demo_user(client):
    seed.run()
    for key in ("ops_manager", "operator", "finance", "compliance", "viewer"):
        assert login(client, f"{key}@northwind.example", settings.demo_password)["permissions"]
    assert login(client, "admin@contoso.example", settings.demo_password)["organization"]


def test_seed_refuses_production(monkeypatch):
    monkeypatch.setattr(settings, "env", "production")
    with pytest.raises(RuntimeError, match="production"):
        seed.run()


def demo_documents(client) -> list[dict]:
    login(client, "org_admin@northwind.example", settings.demo_password)
    return client.get(f"{API}/documents", params={"page_size": 100}).json()["items"]


def test_seed_adds_document_sets_in_each_state_once(client):
    seed.run()
    seed.run()
    documents = demo_documents(client)
    assert sorted((d["filename"], d["status"]) for d in documents) == [
        ("always-fails.pdf", "failed"),
        ("differences-invoice.pdf", "needs_review"),
        ("differences-packing-list.pdf", "needs_review"),
        ("matching-invoice.pdf", "confirmed"),
        ("matching-packing-list.pdf", "confirmed"),
    ]
    by_name = {d["filename"]: d for d in documents}
    ready = client.get(f"{API}/document-sets/{by_name['matching-invoice.pdf']['set_id']}").json()
    assert len(ready["documents"]) == 2 and ready["blocked"] is None
    assert ready["differences"] == []
    apart = client.get(f"{API}/document-sets/{by_name['differences-invoice.pdf']['set_id']}")
    assert apart.json()["differences"]
    served = client.get(f"{API}/documents/{by_name['matching-invoice.pdf']['id']}/file")
    assert served.status_code == 200 and served.content.startswith(b"%PDF")


def test_reset_replaces_documents_and_removes_their_files(client):
    seed.run()
    before = demo_documents(client)
    assert len(before) == 5
    old = {p for p in settings.document_storage_dir.rglob("*") if p.is_file()}
    assert client.post(f"{API}/demo/reset").status_code == 204
    after = demo_documents(client)
    assert len(after) == len(before)
    assert not {d["id"] for d in after} & {d["id"] for d in before}
    new = {p for p in settings.document_storage_dir.rglob("*") if p.is_file()}
    # The four seeded freight invoices have files of their own.
    assert len(new - old) == len(after) + 4 and len(old - new) == len(before) + 4


def northwind(client, db_session):
    seed.run()
    me = login(client, "org_admin@northwind.example", settings.demo_password)
    set_context(db_session, org_id=me["organization"]["id"])
    return me


def test_every_seeded_service_has_a_demo_rate_on_each_busy_route(client, db_session):
    northwind(client, db_session)
    # The invoice demo's carrier has one card of its own, on a route nothing else uses.
    generated = CarrierService.name != "Contract Road"
    services = set(db_session.scalars(select(CarrierService.id).where(generated)))
    cards = db_session.scalars(
        select(RateCard).where(RateCard.carrier_service_id.in_(services))
    ).all()
    assert len(services) == 9
    assert {(c.carrier_service_id, c.origin_country, c.destination_country) for c in cards} == {
        (service, origin, destination)
        for service in services
        for origin, destination in BUSY_ROUTES
    }
    today_ = today()
    assert all(c.data_origin == "seed" and c.valid_from < today_ < c.valid_to for c in cards)
    carrier = client.get(f"{API}/carriers").json()["items"][0]
    assert client.get(f"{API}/carriers/{carrier['id']}/rate-cards").json()[0]["is_demo"] is True


def test_seeded_costs_come_from_the_demo_rates(client, db_session):
    northwind(client, db_session)
    billed = select(Shipment.id).where(Shipment.reference.startswith("NW-INV-"))
    generated = ShipmentPrice.shipment_id.not_in(billed)
    prices = {p.shipment_id: p for p in db_session.scalars(select(ShipmentPrice).where(generated))}
    costs: dict = {}
    for cost in db_session.scalars(select(ShipmentCost)):
        costs[cost.shipment_id, cost.kind] = cost.amount
    assert prices
    assert all(costs[sid, "quoted"] == p.total for sid, p in prices.items())
    ratios = [
        costs[sid, "actual"] / p.total for sid, p in prices.items() if (sid, "actual") in costs
    ]
    assert max(ratios) > Decimal("1.05") and min(ratios) >= Decimal("0.949")
    shipment = client.get(f"{API}/shipments/{next(iter(prices))}").json()
    assert shipment["price"]["is_demo"] is True
    assert shipment["price"]["missing_dimensions"] is False


def test_the_full_demo_has_enough_deliveries_to_compare(client, db_session, monkeypatch):
    monkeypatch.setattr(settings, "demo_shipments", 500)
    northwind(client, db_session)
    found = client.get(f"{API}/performance", params={"group": "service"}).json()["groups"]
    modes = dict(db_session.execute(select(CarrierService.id, CarrierService.mode)).all())
    compared = {}
    for origin, destination in BUSY_ROUTES:
        by_route = client.get(
            f"{API}/performance",
            params={
                "group": "service",
                "origin_country": origin,
                "destination_country": destination,
            },
        ).json()["groups"]
        for group in by_route:
            if group["on_time"]["value"] is not None:
                mode = modes[UUID(group["carrier_service_id"])]
                compared.setdefault((mode, origin, destination), []).append(group)
    assert {mode for (mode, *_), groups in compared.items() if len(groups) >= 2} == {
        "parcel",
        "road",
        "air",
        "ocean",
    }
    # Committed days and the seeded history agree well enough to be believable.
    # The invoice demo's carrier has a handful of shipments, too few to have figures.
    days = {
        s.id: s.transit_days
        for s in db_session.scalars(select(CarrierService))
        if s.name != "Contract Road"
    }
    for group in found:
        if UUID(group["carrier_service_id"]) not in days:
            assert group["transit_days"]["value"] is None
            continue
        committed = days[UUID(group["carrier_service_id"])]
        assert committed - 1.5 <= group["transit_days"]["value"] <= committed + 2
    assert client.get(f"{API}/performance").json()["underperforming"]


def test_resetting_demo_data_replaces_rates_and_prices(client, db_session):
    northwind(client, db_session)
    before = set(db_session.scalars(select(RateCard.id)))
    assert client.post(f"{API}/demo/reset").status_code == 204
    set_context(db_session, org_id=client.get(f"{API}/auth/me").json()["organization"]["id"])
    after = set(db_session.scalars(select(RateCard.id)))
    assert before and len(after) == len(before) and not after & before


def northwind_admin(client) -> None:
    client.cookies.clear()
    login(client, "org_admin@northwind.example", settings.demo_password)


def invoices(client) -> list[dict]:
    listed = client.get(f"{API}/freight-invoices", params={"page_size": 100}).json()["items"]
    return [client.get(f"{API}/freight-invoices/{row['id']}").json() for row in listed]


def test_seeded_invoices_cover_every_state_and_flag(client):
    seed.run()
    northwind_admin(client)
    found = invoices(client)
    assert {i["status"] for i in found} == {"in_review", "recommended", "approved", "disputed"}
    assert {f["kind"] for i in found for f in i["flags"]} == {
        "duplicate_invoice",
        "repeated_line",
        "already_billed",
        "no_shipment",
        "wrong_carrier",
        "cancelled",
        "freight_above",
        "weight_above",
        "surcharge_above",
        "surcharge_unknown",
        "surcharge_confirm",
        "not_tied",
        "total_mismatch",
        "cant_check",
    }
    waiting = next(i for i in found if i["status"] == "recommended")
    assert waiting["recommended_by"] == "Demo Finance / Accounts" and waiting["can_decide"]


def test_samples_behave_after_reset(client):
    seed.run()
    northwind_admin(client)
    for _ in range(2):
        assert client.post(f"{API}/demo/reset").status_code == 204
    assert len(invoices(client)) == 4

    def checked(name: str) -> dict:
        sent_id = sent(client, samples.build(name), name)
        read_all()
        return confirm(client, sent_id)

    assert checked(CLEAN)["flags"] == []
    assert kinds(checked(PROBLEMS)) == {
        "freight_above",
        "weight_above",
        "surcharge_unknown",
        "surcharge_confirm",
        "not_tied",
        "total_mismatch",
    }


def test_freight_seed_is_idempotent_and_contoso_has_none(client):
    seed.run()
    seed.run()
    northwind_admin(client)
    assert len(invoices(client)) == 4
    client.cookies.clear()
    login(client, "admin@contoso.example", settings.demo_password)
    assert invoices(client) == []


def test_seeded_approval_records_actual(client):
    seed.run()
    northwind_admin(client)
    approved = next(i for i in invoices(client) if i["status"] == "approved")
    shipment = approved["sections"][0]["shipment"]["id"]
    costs = client.get(f"{API}/shipments/{shipment}").json()["costs"]
    assert [(c["kind"], c["amount"]) for c in costs] == [("actual", "550.00")]
