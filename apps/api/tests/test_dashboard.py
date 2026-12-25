import time

import pytest

from app.config import settings
from app.demo import seed
from tests.helpers import API, login


def total(client, **params):
    return client.get(f"{API}/shipments", params=params).json()["total"]


def dashboard(client, **params):
    response = client.get(f"{API}/dashboard", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def admin(client):
    seed.run()
    login(client, "org_admin@northwind.example", settings.demo_password)


@pytest.mark.parametrize("filters", [{}, {"mode": "road"}, {"destination": "AE"}])
def test_every_count_matches_the_list_it_links_to(client, filters):
    admin(client)
    data = dashboard(client, **filters)
    counts = data["counts"]
    assert counts["total"] == total(client, **filters)
    for name, params in {
        "in_transit": {"flag": "in_transit"},
        "pending_pickup": {"flag": "pending_pickup"},
        "delayed": {"flag": "delayed"},
        "at_risk": {"flag": "at_risk"},
        "exception": {"flag": "exception"},
        "delivered": {"status": "delivered"},
    }.items():
        assert counts[name] == total(client, **filters, **params), name
    assert sum(counts["by_status"].values()) == counts["total"]
    for status, value in counts["by_status"].items():
        assert value == total(client, **filters, status=status), status
    assert sum(m["shipments"] for m in data["monthly"]) == counts["total"]
    assert sum(m["delivered"] for m in data["monthly"]) == data["on_time"]["delivered"]
    assert sum(c["shipments"] for c in data["carriers"]) == counts["total"]


def test_filters_apply_to_every_section(client):
    admin(client)
    carrier = client.get(f"{API}/carriers").json()["items"][0]
    data = dashboard(client, carrier_id=carrier["id"])
    assert [c["name"] for c in data["carriers"]] == [carrier["name"]]
    ids = {
        i["id"]
        for i in client.get(
            f"{API}/shipments", params={"carrier_id": carrier["id"], "page_size": 100}
        ).json()["items"]
    }
    assert data["recent_events"] and data["locations"]
    assert {e["shipment_id"] for e in data["recent_events"]} <= ids
    assert {p["shipment_id"] for p in data["locations"]} <= ids
    assert all(-90 <= p["lat"] <= 90 for p in data["locations"])


def test_project_limited_user_sees_only_their_projects(client):
    admin(client)
    project = client.get(f"{API}/projects").json()["items"][0]
    expected = total(client, project_id=project["id"])
    role = next(
        r for r in client.get(f"{API}/roles").json()["items"] if r["template_key"] == "viewer"
    )
    password = client.post(
        f"{API}/users",
        json={
            "email": "lim@example.com",
            "full_name": "L",
            "role_id": role["id"],
            "all_projects": False,
            "project_ids": [project["id"]],
        },
    ).json()["temporary_password"]
    login(client, "lim@example.com", password)
    client.post(
        f"{API}/auth/password",
        json={"current_password": password, "new_password": "A-much-longer-pass"},
    )
    assert 0 < dashboard(client)["counts"]["total"] == expected < 28


def test_empty_result_has_zeros_and_no_rate(client):
    admin(client)
    data = dashboard(client, q="nothing-matches-this")
    assert data["counts"]["total"] == 0 and data["on_time"] == {
        "rate": None,
        "on_time": 0,
        "delivered": 0,
    }
    assert data["monthly"] == data["costs"] == data["carriers"] == data["locations"] == []


def test_dashboard_is_fast_on_the_full_demo_set(client, monkeypatch):
    monkeypatch.setattr(settings, "demo_shipments", 500)
    admin(client)
    started = time.perf_counter()
    assert dashboard(client)["counts"]["total"] == 350 + 7  # and the seven the invoices bill
    assert time.perf_counter() - started < 3
