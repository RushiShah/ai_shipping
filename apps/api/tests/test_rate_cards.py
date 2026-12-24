import threading
import time
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.audit.models import AuditLog
from app.carriers.models import CarrierService
from app.db import SessionLocal, set_context
from app.pricing.models import RateCard, ShipmentPrice
from app.shipments.models import Shipment
from tests import factories
from tests.helpers import API, code, login


def add_service(ctx, carrier="BLU", service="Road", mode="road"):
    found = ctx.client.post(
        f"{API}/carriers", json={"name": f"{carrier} Lines", "code": carrier, "modes": [mode]}
    ).json()
    created = ctx.client.post(
        f"{API}/carriers/{found['id']}/services",
        json={"name": service, "mode": mode, "service_level": "standard", "transit_days": 3},
    ).json()
    return found, created


def card_body(service, **extra):
    return {
        "carrier_service_id": service["id"],
        "origin_country": "in",
        "destination_country": "AE",
        "currency": "usd",
        "valid_from": "2026-01-01",
        "valid_to": "2026-06-30",
        "minimum_charge": "80",
        "bands": [{"up_to_kg": "100", "per_kg": "2.40"}, {"up_to_kg": None, "per_kg": "1.90"}],
        "surcharges": [{"name": "Fuel", "kind": "percent", "value": "12", "always": True}],
        **extra,
    }


def post(ctx, service, **extra):
    return ctx.client.post(f"{API}/rate-cards", json=card_body(service, **extra))


def use(ctx, card, on="2026-03-15"):
    """Price a shipment from the card, as the next tasks will."""
    shipment = ctx.create(reference=f"USE-{on}")
    with SessionLocal() as db:
        set_context(db, org_id=ctx.org.id)
        db.add(
            ShipmentPrice(
                organization_id=ctx.org.id,
                shipment_id=shipment["id"],
                rate_card_id=card["id"],
                priced_on=date.fromisoformat(on),
                basis={},
                lines=[],
                total=Decimal("80"),
                currency="USD",
                reason="auto",
            )
        )
        db.commit()


@pytest.fixture
def lane(ctx):
    return add_service(ctx)


def cards(ctx, carrier):
    return ctx.client.get(f"{API}/carriers/{carrier['id']}/rate-cards").json()


def test_add_list_and_delete_a_card(ctx, lane, db_session):
    carrier, service = lane
    created = post(ctx, service)
    assert created.status_code == 201, created.text
    card = created.json()
    assert (card["origin_country"], card["currency"], card["divisor"]) == ("IN", "USD", 3000)
    assert (card["service_name"], card["used"], card["is_demo"]) == ("Road", False, False)
    assert [c["id"] for c in cards(ctx, carrier)] == [card["id"]]
    url = f"{API}/rate-cards/{card['id']}"
    changed = ctx.client.put(url, json=card_body(service, minimum_charge="90"))
    assert changed.json()["minimum_charge"] == "90.00"
    assert ctx.client.delete(url).status_code == 204
    assert cards(ctx, carrier) == []
    set_context(db_session, org_id=ctx.org.id)
    actions = [
        a.action
        for a in db_session.scalars(select(AuditLog).where(AuditLog.entity_type == "rate_card"))
    ]
    assert sorted(actions) == ["create", "delete", "update"]


def test_periods_for_one_service_and_route_cannot_overlap(ctx, lane):
    _, service = lane
    assert post(ctx, service).status_code == 201
    clash = post(ctx, service, valid_from="2026-06-30", valid_to="2026-12-31")
    assert clash.status_code == 409 and code(clash) == "overlapping_card"
    later = post(ctx, service, valid_from="2026-07-01", valid_to="2026-12-31")
    assert later.status_code == 201
    assert post(ctx, service, destination_country="SG").status_code == 201
    moved = ctx.client.put(
        f"{API}/rate-cards/{later.json()['id']}",
        json=card_body(service, valid_from="2026-06-01", valid_to="2026-12-31"),
    )
    assert code(moved) == "overlapping_card"


def test_two_cards_added_at_once_cannot_both_win(ctx, lane):
    _, service = lane
    result = []
    with SessionLocal() as db:
        set_context(db, org_id=ctx.org.id)
        db.scalar(
            select(CarrierService).where(CarrierService.id == service["id"]).with_for_update()
        )
        db.add(
            RateCard(
                organization_id=ctx.org.id,
                carrier_service_id=service["id"],
                origin_country="IN",
                destination_country="AE",
                currency="USD",
                valid_from=date(2026, 1, 1),
                valid_to=date(2026, 6, 30),
                minimum_charge=Decimal("1"),
                divisor=3000,
                bands=[{"up_to_kg": None, "per_kg": "1"}],
                surcharges=[],
            )
        )
        db.flush()
        other = threading.Thread(target=lambda: result.append(post(ctx, service)))
        other.start()
        time.sleep(0.7)
        db.commit()
    other.join(10)
    assert result and code(result[0]) == "overlapping_card"


def test_a_used_card_can_only_have_its_end_date_moved(ctx, lane):
    carrier, service = lane
    card = post(ctx, service).json()
    use(ctx, card, "2026-03-15")
    url = f"{API}/rate-cards/{card['id']}"
    assert code(ctx.client.put(url, json=card_body(service))) == "card_in_use"
    assert code(ctx.client.delete(url)) == "card_in_use"
    assert code(ctx.client.patch(url, json={"valid_to": "2026-03-14"})) == "card_in_use"
    moved = ctx.client.patch(url, json={"valid_to": "2026-03-15"}).json()
    assert (moved["valid_to"], moved["used"], moved["last_priced_on"]) == (
        "2026-03-15",
        True,
        "2026-03-15",
    )
    assert post(ctx, service, valid_from="2026-03-16").status_code == 201
    assert code(ctx.client.patch(url, json={"valid_to": "2026-04-01"})) == "overlapping_card"
    assert len(cards(ctx, carrier)) == 2


def test_services_and_carriers_with_used_cards_cannot_be_deleted(ctx, lane, db_session):
    carrier, service = lane
    use(ctx, post(ctx, service).json())
    url = f"{API}/carriers/{carrier['id']}"
    refused = ctx.client.delete(f"{url}/services/{service['id']}")
    assert refused.status_code == 409 and code(refused) == "card_in_use"
    assert code(ctx.client.delete(url)) == "card_in_use"
    off = ctx.client.patch(f"{url}/services/{service['id']}", json={"is_active": False})
    assert off.json()["is_active"] is False
    assert ctx.client.get(url).json()["services"][0]["is_active"] is False
    set_context(db_session, org_id=ctx.org.id)
    assert db_session.scalar(select(Shipment.id).where(Shipment.carrier_id.is_not(None))) is None


@pytest.mark.parametrize(
    "change",
    [
        {"bands": []},
        {"bands": [{"up_to_kg": "10", "per_kg": "1"}]},
        {"bands": [{"up_to_kg": None, "per_kg": "-1"}]},
        {
            "bands": [
                {"up_to_kg": "10", "per_kg": "1"},
                {"up_to_kg": "5", "per_kg": "1"},
                {"up_to_kg": None, "per_kg": "1"},
            ]
        },
        {"valid_to": "2025-12-31"},
        {"minimum_charge": "-1"},
        {"minimum_charge": "1.005"},
        {"minimum_charge": "1" * 20},
        {"divisor": 0},
        {"currency": "dollars"},
        {"surcharges": [{"name": "x", "kind": "percent", "value": "NaN", "always": True}]},
        {"surcharges": [{"name": "x", "kind": "tax", "value": "1", "always": True}]},
    ],
)
def test_bad_bands_dates_and_amounts_are_refused(ctx, lane, change):
    assert post(ctx, lane[1], **change).status_code == 422


def test_viewers_read_cards_but_cannot_change_them(ctx, lane):
    carrier, service = lane
    card = post(ctx, service).json()
    factories.make_user(ctx.org, "viewer", email="v@example.com")
    login(ctx.client, "v@example.com")
    url = f"{API}/rate-cards/{card['id']}"
    assert len(cards(ctx, carrier)) == 1
    assert post(ctx, service).status_code == 403
    assert ctx.client.put(url, json=card_body(service)).status_code == 403
    assert ctx.client.patch(url, json={"valid_to": "2026-05-01"}).status_code == 403
    assert ctx.client.delete(url).status_code == 403
    assert upload(ctx, HEADER, commit=True).status_code == 403


def test_another_organizations_card_reads_as_404(ctx, lane):
    carrier, service = lane
    card = post(ctx, service).json()
    other = factories.make_org("Org B")
    factories.make_user(other, "org_admin", email="b@example.com")
    login(ctx.client, "b@example.com")
    url = f"{API}/rate-cards/{card['id']}"
    assert ctx.client.get(f"{API}/carriers/{carrier['id']}/rate-cards").status_code == 404
    assert post(ctx, service).status_code == 404
    assert ctx.client.patch(url, json={"valid_to": "2026-05-01"}).status_code == 404
    assert ctx.client.delete(url).status_code == 404
    refused = upload(ctx, "\n".join([HEADER, line()]), commit=True).json()
    assert refused["created"] == 0 and refused["errors"][0]["column"] == "carrier_code"


HEADER = (
    "carrier_code,service,origin_country,destination_country,currency,valid_from,valid_to,"
    "minimum_charge,divisor,band_up_to_kg,per_kg,surcharge_name,surcharge_kind,"
    "surcharge_value,surcharge_always"
)


def line(
    destination="AE",
    start="2026-01-01",
    minimum="80",
    band="",
    rate="",
    surcharge=",,,",
    carrier="BLU",
):
    return (
        f"{carrier},road,IN,{destination},USD,{start},2026-12-31,{minimum},,"
        f"{band},{rate},{surcharge}"
    )


def upload(ctx, text, commit=False):
    return ctx.client.post(
        f"{API}/rate-cards/import",
        params={"commit": commit},
        files={"file": ("r.csv", text.encode(), "text/csv")},
    )


def test_import_saves_all_or_nothing_with_row_errors(ctx, lane):
    carrier, _ = lane
    template = ctx.client.get(f"{API}/rate-cards/import-template")
    assert template.content.decode("utf-8-sig").strip() == HEADER
    good = [
        HEADER,
        line(band="100", rate="2.4"),
        line(rate="1.9", surcharge="Fuel,percent,12,yes"),
        line(surcharge="Remote,fixed,25,no"),
    ]
    checked = upload(ctx, "\n".join(good)).json()
    assert (checked["total_rows"], checked["valid_rows"], checked["created"]) == (3, 3, 0)
    assert checked["errors"] == [] and cards(ctx, carrier) == []

    bad = [
        *good,
        line("SG", band="=1+1", rate="2"),  # row 5: formula text
        line("GB", rate="abc"),  # row 6: bad number
        line("US", band="50", rate="1"),  # row 7: bands out of order
        line("US", band="10", rate="1"),
        line("US", rate="1"),
        line("DE", start="1 Jan", rate="1"),  # row 10: not a date
        line("FR", rate="1"),  # rows 11-12: card cells disagree
        line("FR", minimum="90", surcharge="Fuel,percent,12,yes"),
        line("AE", start="2026-02-01", rate="1"),  # row 13: overlaps the first card
        line("NL", rate="1", carrier="NOPE"),  # row 14
    ]
    result = upload(ctx, "\n".join(bad), commit=True).json()
    assert result["created"] == 0
    assert {(e["row"], e["column"]) for e in result["errors"]} == {
        (5, "band_up_to_kg"),
        (6, "per_kg"),
        (7, "band_up_to_kg"),
        (10, "valid_from"),
        (12, "minimum_charge"),
        (13, "valid_from"),
        (14, "carrier_code"),
    }
    assert cards(ctx, carrier) == []

    assert upload(ctx, "\n".join(good), commit=True).json()["created"] == 1
    saved = cards(ctx, carrier)[0]
    assert [b["up_to_kg"] for b in saved["bands"]] == ["100", None]
    assert [(s["name"], s["always"]) for s in saved["surcharges"]] == [
        ("Fuel", True),
        ("Remote", False),
    ]


@pytest.mark.parametrize("what", ["service", "carrier"])
def test_removing_unused_cards_with_their_owner_is_audited(ctx, lane, db_session, what):
    carrier, service = lane
    card = post(ctx, service).json()
    url = f"{API}/carriers/{carrier['id']}"
    target = f"{url}/services/{service['id']}" if what == "service" else url
    assert ctx.client.delete(target).status_code == 204
    set_context(db_session, org_id=ctx.org.id)
    [entry] = db_session.scalars(
        select(AuditLog).where(AuditLog.entity_type == "rate_card", AuditLog.action == "delete")
    ).all()
    assert str(entry.entity_id) == card["id"]
    assert entry.before["origin_country"] == "IN"
