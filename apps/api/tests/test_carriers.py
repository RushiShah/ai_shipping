import pytest
from sqlalchemy import select

from app.audit.models import AuditLog
from app.db import set_context
from tests import factories
from tests.helpers import API, code, login

BODY = {"name": "Blue Freight", "code": "blu", "modes": ["road", "air"]}


@pytest.fixture
def org(client):
    org = factories.make_org("Org A")
    factories.make_user(org, "org_admin", email="admin@example.com")
    login(client, "admin@example.com")
    return org


def test_create_list_update_and_services(client, org, db_session):
    created = client.post(f"{API}/carriers", json=BODY)
    assert created.status_code == 201 and created.json()["code"] == "BLU"
    url = f"{API}/carriers/{created.json()['id']}"
    service = client.post(
        f"{url}/services",
        json={"name": "Express", "mode": "air", "service_level": "express", "transit_days": 3},
    )
    assert service.status_code == 201
    assert [s["name"] for s in client.get(url).json()["services"]] == ["Express"]
    assert client.patch(url, json={"is_active": False}).json()["is_active"] is False
    assert client.get(f"{API}/carriers").json()["total"] == 1
    assert client.delete(f"{url}/services/{service.json()['id']}").status_code == 204
    assert client.delete(url).status_code == 204
    set_context(db_session, org_id=org.id)
    actions = {(a.action, a.entity_type) for a in db_session.scalars(select(AuditLog))}
    assert {("create", "carrier"), ("update", "carrier"), ("delete", "carrier")} <= actions


def test_duplicate_code_is_409_in_any_case(client, org):
    client.post(f"{API}/carriers", json=BODY)
    r = client.post(f"{API}/carriers", json={**BODY, "name": "Other", "code": "BLU"})
    assert r.status_code == 409 and code(r) == "duplicate_code"


@pytest.mark.parametrize(
    "change", [{"modes": []}, {"modes": ["rocket"]}, {"code": ""}, {"name": "  "}]
)
def test_invalid_carrier_is_422(client, org, change):
    assert client.post(f"{API}/carriers", json={**BODY, **change}).status_code == 422


def test_other_organization_carrier_is_404(client, org):
    carrier_id = client.post(f"{API}/carriers", json=BODY).json()["id"]
    other = factories.make_org("Org B")
    factories.make_user(other, "org_admin", email="b@example.com")
    login(client, "b@example.com")
    url = f"{API}/carriers/{carrier_id}"
    assert client.get(url).status_code == 404
    assert client.patch(url, json={"name": "x"}).status_code == 404
    assert client.delete(url).status_code == 404
    assert client.get(f"{API}/carriers").json()["total"] == 0
