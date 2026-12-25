from datetime import date

from tests import factories
from tests.helpers import API, login
from tests.test_rate_cards import add_service, post

PACKAGES = [{"count": 2, "weight": "50", "weight_unit": "kg"}]


def setup(ctx, **card):
    """A road service with a card from India to the Emirates: 100 kg costs 268.80."""
    carrier, service = add_service(ctx)
    year = {"valid_from": "2020-01-01", "valid_to": "2035-12-31"}
    assert post(ctx, service, **{**year, **card}).status_code == 201
    return carrier, service


def shipment(ctx, carrier, service, **extra):
    return ctx.create(
        carrier_id=carrier["id"],
        carrier_service_id=service["id"],
        **{"packages": PACKAGES, **extra},
    )


def change(ctx, found, **extra):
    response = ctx.client.patch(
        f"{API}/shipments/{found['id']}", json={"version": ctx.get(found)["version"], **extra}
    )
    assert response.status_code == 200, response.text
    return response.json()


def recalculate(ctx, found):
    return ctx.client.post(f"{API}/shipments/{found['id']}/price")


def test_a_shipment_is_priced_when_it_has_service_packages_and_a_card(ctx):
    found = shipment(ctx, *setup(ctx))
    price = found["price"]
    assert (price["total"], price["currency"], price["reason"]) == ("268.80", "USD", "auto")
    assert (price["chargeable_kg"], price["rate_per_kg"]) == ("100.000", "2.40")
    assert [(line["label"], line["amount"]) for line in price["lines"]] == [
        ("Freight", "240.00"),
        ("Fuel (12%)", "28.80"),
    ]
    assert price["missing_dimensions"] is True and price["is_demo"] is False
    assert price["priced_on"] == date.today().isoformat()
    assert found["price_missing"] is None and len(found["price_history"]) == 1


def test_changing_weight_before_pickup_adds_a_price_and_keeps_the_old(ctx):
    found = shipment(ctx, *setup(ctx))
    heavier = change(ctx, found, packages=[{"count": 1, "weight": "200", "weight_unit": "kg"}])
    assert heavier["price"]["total"] == "425.60"
    assert [p["total"] for p in heavier["price_history"]] == ["425.60", "268.80"]


def test_an_unrelated_edit_adds_nothing(ctx):
    found = shipment(ctx, *setup(ctx))
    assert len(change(ctx, found, reference="NEW-REF")["price_history"]) == 1
    assert len(change(ctx, found, packages=PACKAGES)["price_history"]) == 1


def test_the_pickup_date_chooses_the_card(ctx):
    carrier, service = setup(ctx, valid_to="2026-12-31")
    post(
        ctx,
        service,
        valid_from="2027-01-01",
        valid_to="2027-12-31",
        bands=[{"up_to_kg": None, "per_kg": "3"}],
        surcharges=[],
    )
    found = shipment(ctx, carrier, service, planned_pickup="2026-12-28")
    assert found["price"]["total"] == "268.80"
    assert change(ctx, found, planned_pickup="2027-01-05")["price"]["total"] == "300.00"


def test_after_pickup_the_price_is_frozen_until_recalculated(ctx):
    found = shipment(ctx, *setup(ctx))
    ctx.move(found, "ready_for_dispatch", "booked", "pickup_scheduled", "picked_up")
    after = change(ctx, found, packages=[{"count": 1, "weight": "200", "weight_unit": "kg"}])
    assert after["price"]["total"] == "268.80" and len(after["price_history"]) == 1
    again = recalculate(ctx, found).json()
    assert (again["price"]["total"], again["price"]["reason"]) == ("425.60", "manual")
    assert len(recalculate(ctx, found).json()["price_history"]) == 2


def test_the_reason_for_no_price_is_given(ctx):
    carrier, service = setup(ctx)
    plain = ctx.create(reference="A", packages=PACKAGES)
    assert (plain["price"], plain["price_missing"]) == (None, "no_service")
    empty = shipment(ctx, carrier, service, reference="B", packages=[])
    assert (empty["price"], empty["price_missing"]) == (None, "no_packages")
    away = shipment(ctx, carrier, service, reference="C", destination_country="SG")
    assert (away["price"], away["price_missing"]) == (None, "no_rate_card")
    # A price that no longer describes the shipment is history, not the expected price.
    moved = shipment(ctx, carrier, service, reference="D")
    moved = change(ctx, moved, destination_country="SG")
    assert (moved["price"], moved["price_missing"]) == (None, "no_rate_card")
    assert len(moved["price_history"]) == 1


def test_pricing_never_touches_entered_costs(ctx):
    found = shipment(ctx, *setup(ctx))
    costs = [{"kind": "quoted", "amount": "1.00", "currency": "EUR"}]
    ctx.client.put(
        f"{API}/shipments/{found['id']}/costs", json={"version": found["version"], "costs": costs}
    )
    change(ctx, found, packages=[{"count": 1, "weight": "1", "weight_unit": "kg"}])
    assert recalculate(ctx, found).json()["costs"] == costs


def test_recalculate_needs_update_permission_and_project_access(ctx):
    found = shipment(ctx, *setup(ctx))
    factories.make_user(ctx.org, "viewer", email="v@example.com")
    login(ctx.client, "v@example.com")
    assert recalculate(ctx, found).status_code == 403
    assert ctx.get(found)["price"]["total"] == "268.80"

    factories.make_user(ctx.org, "operator", email="o@example.com")
    other = factories.add_project(ctx.org, "Elsewhere")
    factories.limit_to_projects(ctx.org, "o@example.com", [other])
    login(ctx.client, "o@example.com")
    assert recalculate(ctx, found).status_code == 404


def test_rates_are_hidden_without_permission_to_view_carriers(ctx):
    found = shipment(ctx, *setup(ctx))
    factories.make_custom_role_user(ctx.org, "n@example.com", {"shipments:view"})
    login(ctx.client, "n@example.com")
    seen = ctx.get(found)
    assert (seen["price"], seen["price_history"], seen["price_missing"]) == (None, [], None)


def test_imported_shipments_say_why_they_are_not_priced(ctx):
    setup(ctx)
    text = (
        "reference,project,mode,carrier_code,origin_city,origin_country,destination_city,"
        "destination_country,package_count,weight,weight_unit\n"
        "IMP-1,Org A project,road,BLU,Pune,IN,Dubai,AE,2,50,kg"
    )
    done = ctx.client.post(
        f"{API}/shipments/import",
        params={"commit": True},
        files={"file": ("s.csv", text.encode(), "text/csv")},
    ).json()
    assert done["created"] == 1, done
    found = ctx.client.get(f"{API}/shipments", params={"q": "IMP-1"}).json()["items"][0]
    # CSV rows name a carrier but no service, so the reason is shown instead.
    assert ctx.get(found)["price_missing"] == "no_service"


def test_a_price_for_another_route_never_comes_back_as_expected(ctx):
    carrier, service = setup(ctx)
    picked = shipment(ctx, carrier, service, reference="A")
    change(ctx, picked, destination_country="SG")
    ctx.move(picked, "ready_for_dispatch", "booked", "pickup_scheduled", "picked_up")
    assert ctx.get(picked)["price"] is None

    waiting = shipment(ctx, carrier, service, reference="B")
    change(ctx, waiting, destination_country="SG")
    year = {"valid_from": "2020-01-01", "valid_to": "2035-12-31"}
    assert post(ctx, service, destination_country="SG", **year).status_code == 201
    seen = ctx.get(waiting)
    assert (seen["price"], seen["price_missing"], len(seen["price_history"])) == (None, None, 1)
    assert recalculate(ctx, waiting).json()["price"]["total"] == "268.80"


def test_a_price_returns_when_the_shipment_goes_back_to_its_route(ctx):
    found = shipment(ctx, *setup(ctx))
    change(ctx, found, destination_country="SG")
    back = change(ctx, found, destination_country="AE")
    assert back["price"]["total"] == "268.80" and len(back["price_history"]) == 2


def test_an_exception_before_pickup_does_not_freeze_the_price(ctx):
    found = shipment(ctx, *setup(ctx))
    ctx.move(found, "ready_for_dispatch", "booked", "pickup_scheduled", "exception")
    heavier = change(ctx, found, packages=[{"count": 1, "weight": "200", "weight_unit": "kg"}])
    assert heavier["price"]["total"] == "425.60"


def test_an_exception_after_pickup_keeps_the_price_frozen(ctx):
    found = shipment(ctx, *setup(ctx))
    ctx.move(found, "ready_for_dispatch", "booked", "pickup_scheduled", "picked_up", "exception")
    heavier = change(ctx, found, packages=[{"count": 1, "weight": "200", "weight_unit": "kg"}])
    assert heavier["price"]["total"] == "268.80"


def test_a_price_too_large_to_record_is_a_reason_not_a_crash(ctx):
    carrier, service = setup(ctx)
    huge = [
        {
            "count": 1,
            "weight": "1",
            "weight_unit": "kg",
            "length": "120000",
            "width": "80000",
            "height": "1000000",
            "dimension_unit": "cm",
        }
    ]
    found = shipment(ctx, carrier, service, packages=huge)
    assert (found["price"], found["price_missing"]) == (None, "too_large")
    assert recalculate(ctx, found).json()["price_missing"] == "too_large"
    normal = change(ctx, found, packages=PACKAGES)
    assert normal["price"]["total"] == "268.80"
    again = change(ctx, normal, packages=huge)
    assert (again["price"], again["price_missing"]) == (None, "too_large")
