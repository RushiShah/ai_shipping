import pytest

from tests import factories
from tests.helpers import API, login


class Ctx:
    def __init__(self, client, org):
        self.client, self.org = client, org
        self.project = client.get(f"{API}/projects").json()["items"][0]["id"]

    def body(self, **extra):
        return {
            "project_id": self.project,
            "reference": "SHP-1",
            "mode": "road",
            "origin_city": "Pune",
            "origin_country": "in",
            "destination_city": "Dubai",
            "destination_country": "AE",
            **extra,
        }

    def create(self, **extra):
        response = self.client.post(f"{API}/shipments", json=self.body(**extra))
        assert response.status_code == 201, response.text
        return response.json()

    def get(self, shipment):
        return self.client.get(f"{API}/shipments/{shipment['id']}").json()

    def move(self, shipment, *statuses):
        for status in statuses:
            response = self.client.post(
                f"{API}/shipments/{shipment['id']}/status",
                json={"to": status, "version": self.get(shipment)["version"]},
            )
            assert response.status_code == 200, response.text
        return response.json()


@pytest.fixture
def ctx(client):
    org = factories.make_org("Org A")
    factories.make_user(org, "org_admin", email="admin@example.com")
    login(client, "admin@example.com")
    return Ctx(client, org)
