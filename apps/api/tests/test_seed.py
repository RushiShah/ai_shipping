import pytest
from sqlalchemy import func, select

from app.config import settings
from app.demo import seed
from app.identity.models import User
from tests.helpers import API, login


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
