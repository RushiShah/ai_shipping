import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app import bootstrap, ratelimit
from app.config import Settings, settings
from app.db import SessionLocal, set_context
from app.identity import repository
from app.identity.models import Membership, User
from tests.helpers import API

SAFE = {
    "env": "production",
    "database_url": "postgresql+psycopg://logistics_app:Zq8-long-random@db/logistics",
    "worker_database_url": "postgresql+psycopg://logistics_worker:Yw7-long-random@db/logistics",
    "migration_database_url": "postgresql+psycopg://logistics_owner:Xe6-long-random@db/logistics",
}


def test_production_refuses_development_passwords_and_insecure_cookies():
    Settings(_env_file=None, **SAFE)
    for unsafe in (
        {"database_url": "postgresql+psycopg://logistics_app:app_dev@db/logistics"},
        {"worker_database_url": "postgresql+psycopg://logistics_worker:short@db/logistics"},
        {"cookie_secure": False},
        {"metrics_token": "abc"},
    ):
        with pytest.raises(ValidationError):
            Settings(_env_file=None, **{**SAFE, **unsafe})
    Settings(_env_file=None, env="local")  # development keeps its defaults


def test_responses_carry_security_headers(client):
    headers = client.get(f"{API}/health").headers
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "SAMEORIGIN"
    assert headers["referrer-policy"] == "same-origin"
    assert headers["cache-control"] == "no-store"


def test_too_many_requests_are_refused_and_health_is_not_counted(client, monkeypatch):
    monkeypatch.setattr(settings, "requests_per_minute", 3)
    ratelimit.reset()
    statuses = [client.get(f"{API}/auth/me").status_code for _ in range(5)]
    assert statuses == [401, 401, 401, 429, 429]
    refused = client.get(f"{API}/auth/me")
    assert refused.json()["error"]["code"] == "rate_limited" and refused.headers["retry-after"]
    assert client.get(f"{API}/health").status_code == 200
    ratelimit.reset()


def test_metrics_need_the_token_and_do_not_exist_without_one(client, monkeypatch):
    assert client.get(f"{API}/metrics").status_code == 404
    monkeypatch.setattr(settings, "metrics_token", "a-long-enough-metrics-token")
    assert client.get(f"{API}/metrics").status_code == 404
    client.get(f"{API}/health")
    found = client.get(
        f"{API}/metrics", headers={"Authorization": "Bearer a-long-enough-metrics-token"}
    )
    assert found.status_code == 200
    assert 'http_requests_total{method="GET",status="2xx"}' in found.text


def test_bootstrap_creates_the_first_organization_once(db_session):
    args = ("Acme Freight", "Owner@Acme.example", "a long first password")
    bootstrap.create(*args)
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == "owner@acme.example"))
        assert user.must_change_password
        (org,) = repository.user_organizations(user.id)
        assert org.name == "Acme Freight"
        set_context(db, org_id=org.id)
        assert db.scalar(select(Membership).where(Membership.user_id == user.id))
    with pytest.raises(ValueError, match="already"):
        bootstrap.create(*args)
    with pytest.raises(ValueError, match="12"):
        bootstrap.create("Other", "o@example.com", "short")
