from datetime import UTC, datetime, time, timedelta
from decimal import Decimal

import pytest

from app.db import SessionLocal, set_context
from app.shipments.models import Shipment, ShipmentCost, StatusHistory
from app.shipments.repository import today
from tests import factories
from tests.helpers import API, login
from tests.test_rate_cards import add_service


@pytest.fixture
def lane(ctx):
    return add_service(ctx)


class Fleet:
    """Shipments with a history, written straight to the database."""

    def __init__(self, ctx):
        self.ctx, self.made = ctx, 0

    def add(
        self,
        lane,
        *,
        ago=30,
        took=3,
        due=4,
        delivered=True,
        ever=(),
        picked=True,
        cost=None,
        currency="USD",
        route=("IN", "AE"),
        **extra,
    ):
        """Picked up `ago` days ago, due `due` and delivered `took` days after that."""
        self.made += 1
        carrier, service = lane
        pickup = today() - timedelta(days=ago)
        status = "delivered" if delivered else "in_transit"
        with SessionLocal() as db:
            set_context(db, org_id=self.ctx.org.id)
            values = {
                "organization_id": self.ctx.org.id,
                "project_id": self.ctx.project,
                "reference": f"P-{self.made:03}",
                "mode": service["mode"],
                "status": status,
                "carrier_id": carrier["id"],
                "carrier_service_id": service["id"],
                "origin_city": "A",
                "origin_country": route[0],
                "destination_city": "B",
                "destination_country": route[1],
                "estimated_delivery": pickup + timedelta(days=due),
                "actual_delivery": pickup + timedelta(days=took) if delivered else None,
                "data_origin": "manual",
                **extra,
            }
            shipment = Shipment(**values)
            db.add(shipment)
            db.flush()
            steps = (["picked_up"] if picked else []) + list(ever)
            for offset, step in enumerate(steps):
                db.add(
                    StatusHistory(
                        organization_id=self.ctx.org.id,
                        shipment_id=shipment.id,
                        from_status=None,
                        to_status=step,
                        changed_at=datetime.combine(pickup, time(8), UTC) + timedelta(hours=offset),
                        source="manual",
                    )
                )
            if cost is not None:
                db.add(
                    ShipmentCost(
                        organization_id=self.ctx.org.id,
                        shipment_id=shipment.id,
                        kind="actual",
                        amount=Decimal(cost),
                        currency=currency,
                    )
                )
            db.commit()
            return str(shipment.id)

    def many(self, count, lane, **extra):
        return [self.add(lane, **extra) for _ in range(count)]


@pytest.fixture
def fleet(ctx):
    return Fleet(ctx)


def figures(ctx, **params):
    response = ctx.client.get(f"{API}/performance", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def only(ctx, **params):
    [group] = figures(ctx, **params)["groups"]
    return group


def behind(ctx, metric, **params):
    response = ctx.client.get(
        f"{API}/performance/shipments", params={"metric": metric, "page_size": 100, **params}
    )
    assert response.status_code == 200, response.text
    return {s["id"] for s in response.json()["items"]}


def test_on_time_and_transit_are_over_delivered_shipments(ctx, fleet, lane):
    fleet.many(8, lane, took=3)
    fleet.many(2, lane, took=8)  # late
    fleet.many(5, lane, delivered=False)
    group = only(ctx)
    assert (group["carrier_name"], group["shipments"]) == ("BLU Lines", 15)
    assert (group["on_time"]["value"], group["on_time"]["count"]) == (0.8, 10)
    assert (group["transit_days"]["value"], group["transit_days"]["count"]) == (4.0, 10)


def test_delay_and_exception_rates_are_over_all_picked_up_shipments(ctx, fleet, lane):
    fleet.many(6, lane)
    fleet.add(lane, took=9)  # delivered late
    fleet.add(lane, ever=["delayed"])  # marked delayed, then on time
    fleet.add(lane, delivered=False, ever=["damaged"])
    fleet.add(lane, delivered=False, ever=["exception", "lost"])  # counted once
    group = only(ctx)
    assert (group["delay_rate"]["value"], group["delay_rate"]["count"]) == (0.2, 10)
    assert (group["exception_rate"]["value"], group["exception_rate"]["count"]) == (0.2, 10)


def test_nine_shipments_is_not_enough_and_ten_is(ctx, fleet, lane):
    fleet.many(9, lane)
    group = only(ctx)
    assert (group["on_time"]["value"], group["on_time"]["count"]) == (None, 9)
    assert group["delay_rate"]["value"] is None and group["transit_days"]["value"] is None
    fleet.add(lane)
    assert only(ctx)["on_time"]["value"] == 1.0


def test_cost_is_averaged_per_currency(ctx, fleet, lane):
    fleet.many(9, lane, cost="100")
    fleet.add(lane, cost="100.05")
    fleet.many(3, lane, cost="50", currency="EUR")
    fleet.add(lane)  # no actual cost entered
    assert only(ctx)["average_cost"] == [
        {"currency": "EUR", "value": None, "count": 3},
        {"currency": "USD", "value": "100.01", "count": 10},
    ]


def test_the_previous_period_is_reported_beside_the_current(ctx, fleet, lane):
    fleet.many(10, lane, ago=10)
    fleet.many(5, lane, ago=40)
    fleet.many(5, lane, ago=40, took=9)
    fleet.many(3, lane, ago=80)  # before both periods
    start, end = today() - timedelta(days=29), today()
    found = figures(ctx, start=start.isoformat(), end=end.isoformat())
    assert found["previous_end"] == (start - timedelta(days=1)).isoformat()
    assert found["previous_start"] == (start - timedelta(days=30)).isoformat()
    [group] = found["groups"]
    assert (group["on_time"]["value"], group["on_time"]["previous"]) == (1.0, 0.5)
    assert group["shipments"] == 10


def test_figures_can_be_filtered_and_grouped_by_service(ctx, fleet, lane):
    carrier = lane[0]
    express = ctx.client.post(
        f"{API}/carriers/{carrier['id']}/services",
        json={"name": "Air", "mode": "air", "service_level": "express", "transit_days": 1},
    ).json()
    fleet.many(2, lane)
    fleet.many(3, (carrier, express), route=("DE", "US"))
    assert only(ctx)["shipments"] == 5
    by_service = figures(ctx, group="service")["groups"]
    assert [(g["service_name"], g["shipments"]) for g in by_service] == [("Air", 3), ("Road", 2)]
    assert only(ctx, mode="air")["shipments"] == 3
    assert only(ctx, origin_country="de", destination_country="US")["shipments"] == 3
    assert figures(ctx, carrier_service_id=express["id"])["groups"][0]["shipments"] == 3
    assert figures(ctx, origin_country="SG")["groups"] == []


def test_an_underperforming_route_needs_ten_points_and_ten_shipments(ctx, fleet, lane):
    other = add_service(ctx, carrier="RED")
    fleet.many(7, lane)
    fleet.many(3, lane, took=9)  # 70% against 85% for the route
    fleet.many(10, other)
    fleet.many(9, lane, took=9, route=("IN", "SG"))  # too few to judge
    fleet.many(20, other, route=("IN", "SG"))
    [flag] = figures(ctx)["underperforming"]
    assert flag == {
        "carrier_id": lane[0]["id"],
        "carrier_name": "BLU Lines",
        "origin_country": "IN",
        "destination_country": "AE",
        "mode": "road",
        "on_time": 0.7,
        "route_on_time": 0.85,
        "count": 10,
    }
    assert figures(ctx, carrier_id=other[0]["id"])["underperforming"] == []
    assert len(figures(ctx, carrier_id=lane[0]["id"])["underperforming"]) == 1
    fleet.many(2, lane)  # 75% against 86%: still 11 points
    assert len(figures(ctx)["underperforming"]) == 1
    fleet.many(2, lane)  # 79% against 88%: under 10 points
    assert figures(ctx)["underperforming"] == []


def test_the_drill_down_lists_exactly_the_shipments_counted(ctx, fleet, lane):
    good = fleet.many(3, lane, cost="10")
    late = fleet.many(2, lane, took=9)
    euro = fleet.many(2, lane, delivered=False, cost="10", currency="EUR")
    broken = fleet.many(1, lane, delivered=False, ever=["damaged"])
    carrier = {"carrier_id": lane[0]["id"]}
    delivered = set(good + late)
    everything = set(good + late + euro + broken)
    assert behind(ctx, "on_time", **carrier) == delivered
    assert behind(ctx, "transit_days", **carrier) == delivered
    assert behind(ctx, "delay_rate", **carrier) == everything
    assert behind(ctx, "exception_rate", **carrier) == everything
    assert behind(ctx, "average_cost", currency="EUR", **carrier) == set(euro)
    assert behind(ctx, "average_cost", currency="USD", **carrier) == set(good)


def test_never_picked_up_deleted_and_no_carrier_are_left_out(ctx, fleet, lane):
    kept = fleet.add(lane)
    fleet.add(lane, delivered=False, picked=False)
    fleet.add(lane, deleted_at=datetime.now(UTC))
    fleet.add(lane, carrier_id=None, carrier_service_id=None)
    assert only(ctx)["shipments"] == 1
    assert behind(ctx, "delay_rate") == {kept}


def test_project_limits_and_organizations_apply_to_every_figure(ctx, fleet, lane):
    other = add_service(ctx, carrier="RED")
    away = factories.add_project(ctx.org, "Elsewhere")
    mine = fleet.many(2, lane, cost="10")
    fleet.many(10, lane, took=9, project_id=away)
    fleet.many(10, other, project_id=away)
    assert len(figures(ctx)["underperforming"]) == 1

    factories.make_user(ctx.org, "operator", email="o@example.com")
    factories.limit_to_projects(ctx.org, "o@example.com", [ctx.project])
    login(ctx.client, "o@example.com")
    group = only(ctx)
    assert (group["shipments"], group["average_cost"][0]["count"]) == (2, 2)
    assert figures(ctx)["underperforming"] == []
    assert behind(ctx, "on_time") == set(mine)

    org_b = factories.make_org("Org B")
    factories.make_user(org_b, "org_admin", email="b@example.com")
    login(ctx.client, "b@example.com")
    assert figures(ctx)["groups"] == [] and behind(ctx, "on_time") == set()


def test_figures_need_carrier_and_shipment_access_and_sane_dates(ctx, lane):
    bad = ctx.client.get(f"{API}/performance", params={"start": "2026-02-01", "end": "2026-01-01"})
    assert bad.status_code == 422
    ancient = ctx.client.get(f"{API}/performance", params={"start": "0001-01-01"})
    assert ancient.status_code == 422
    factories.make_custom_role_user(ctx.org, "n@example.com", {"carriers:view"})
    login(ctx.client, "n@example.com")
    assert ctx.client.get(f"{API}/performance").status_code == 403
    url = f"{API}/performance/shipments"
    assert ctx.client.get(url, params={"metric": "on_time"}).status_code == 403
