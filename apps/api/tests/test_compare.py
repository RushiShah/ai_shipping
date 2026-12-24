import pytest

from tests import factories
from tests.helpers import API, login
from tests.test_performance import Fleet
from tests.test_rate_cards import add_service, post

PACKAGES = [{"count": 1, "weight": "100", "weight_unit": "kg"}]
YEAR = {"valid_from": "2020-01-01", "valid_to": "2035-12-31", "surcharges": []}


def lane(ctx, code, rate, **card):
    pair = add_service(ctx, carrier=code)
    bands = [{"up_to_kg": None, "per_kg": rate}]
    assert post(ctx, pair[1], **{**YEAR, "bands": bands, **card}).status_code == 201
    return pair


@pytest.fixture
def two(ctx):
    return lane(ctx, "BLU", "2"), lane(ctx, "RED", "3")


def compare(ctx, **body):
    typed = {
        "origin_country": "IN",
        "destination_country": "ae",
        "mode": "road",
        "packages": PACKAGES,
    }
    response = ctx.client.post(
        f"{API}/compare", json=body if "shipment_id" in body else typed | body
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_compare_from_a_shipment_uses_its_route_weight_and_date(ctx, two):
    cheap, _ = two
    Fleet(ctx).many(12, cheap)
    shipment = ctx.create(packages=PACKAGES, planned_pickup="2030-01-10")
    result = compare(ctx, shipment_id=shipment["id"], arrive_by="2030-01-13")
    assert (result["pickup_date"], result["origin_country"]) == ("2030-01-10", "IN")
    first, second = result["options"]
    assert (first["carrier_name"], first["total"], first["meets_date"]) == (
        "BLU Lines",
        "200.00",
        True,
    )
    assert (first["on_time"], first["on_time_count"]) == (1.0, 12)
    assert (second["total"], second["on_time"], second["on_time_count"]) == ("300.00", None, 0)
    assert result["suggested"] == first["service_id"]
    assert result["explanation"][0] == "Cheapest at USD 200.00: BLU Lines Road."
    assert result["explanation"][-1] == (
        "Some packages have no dimensions, so prices use actual weight only."
    )
    assert result["demo_rates"] is False
    too_soon = compare(ctx, shipment_id=shipment["id"], arrive_by="2030-01-11")
    assert too_soon["suggested"] is None


def test_compare_with_typed_details_and_a_route_without_cards(ctx, two):
    result = compare(ctx, destination_country="SG")
    assert [o["total"] for o in result["options"]] == [None, None]
    assert result["suggested"] is None
    assert result["explanation"][0] == "No suggestion: no option has a rate on file."
    priced = compare(ctx)
    assert [line["amount"] for line in priced["options"][0]["lines"]] == ["200.00"]
    empty = ctx.create(reference="EMPTY")
    none = compare(ctx, shipment_id=empty["id"])
    assert none["explanation"][-1] == "This shipment has no packages, so nothing can be priced."


def test_inactive_carriers_and_services_are_not_offered(ctx, two):
    cheap, dear = two
    ctx.client.patch(f"{API}/carriers/{cheap[0]['id']}", json={"is_active": False})
    assert [o["carrier_name"] for o in compare(ctx)["options"]] == ["RED Lines"]
    url = f"{API}/carriers/{dear[0]['id']}/services/{dear[1]['id']}"
    ctx.client.patch(url, json={"is_active": False})
    assert compare(ctx)["options"] == []
    assert compare(ctx, mode="ocean")["options"] == []


def test_the_default_priority_is_the_organizations_and_can_be_overridden(ctx, two):
    assert ctx.client.get(f"{API}/organization").json()["carrier_priority"] == "cost"
    updated = ctx.client.patch(f"{API}/organization", json={"carrier_priority": "speed"})
    assert updated.json()["carrier_priority"] == "speed"
    assert compare(ctx)["priority"] == "speed"
    assert compare(ctx, priority="cost")["priority"] == "cost"


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"origin_country": "IN", "destination_country": "AE", "mode": "road"},
        {"shipment_id": "00000000-0000-0000-0000-000000000000", "mode": "road"},
    ],
)
def test_an_incomplete_or_mixed_request_is_refused(ctx, body):
    assert ctx.client.post(f"{API}/compare", json=body).status_code == 422


def test_compare_changes_nothing_and_respects_project_access(ctx, two):
    shipment = ctx.create(packages=PACKAGES)
    before = ctx.get(shipment)
    compare(ctx, shipment_id=shipment["id"])
    assert ctx.get(shipment) == before

    away = factories.add_project(ctx.org, "Elsewhere")
    factories.make_user(ctx.org, "operator", email="o@example.com")
    factories.limit_to_projects(ctx.org, "o@example.com", [away])
    login(ctx.client, "o@example.com")
    refused = ctx.client.post(f"{API}/compare", json={"shipment_id": shipment["id"]})
    assert refused.status_code == 404


def test_a_shipment_without_packages_does_not_read_as_a_missing_rate(ctx, two):
    shipment = ctx.create(reference="EMPTY")
    result = compare(ctx, shipment_id=shipment["id"])
    assert [(o["total"], o["has_rate"]) for o in result["options"]] == [(None, True)] * 2
    assert result["explanation"] == [
        "No suggestion: there is nothing to price.",
        "This shipment has no packages, so nothing can be priced.",
    ]
    away = compare(ctx, destination_country="SG")
    assert [o["has_rate"] for o in away["options"]] == [False, False]
